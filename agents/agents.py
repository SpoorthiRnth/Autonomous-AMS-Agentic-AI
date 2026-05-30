"""
agents.py
─────────
All AutoGen agents for the App Management Support System.

Agents:
  1. OrchestratorAgent  — reads incident + playbook, plans and delegates
  2. SQLAgent           — runs all investigation queries
  3. ResolverAgent      — interprets findings and proposes/executes resolution
  4. VMOneAgent         — updates incident status and audit logs

Flow per incident:
  Orchestrator → SQL Agent → Resolver Agent → VMOne Agent
  (with human-in-loop pause at Resolver if proposal requires approval)
"""

import json
import os
import sys
from datetime import datetime
from colorama import Fore, Style, init

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import autogen
from tools.sql_tools import (
    get_incident, get_app_by_id, get_app_metrics, get_app_configs,
    get_config_by_key, get_error_logs, get_deployments,
    get_service_dependencies, get_audit_logs, get_stale_dependency_checks,
    propose_config_update, propose_app_status_update, propose_deployment_rollback,
    execute_approved_proposal, update_incident_status, write_audit_log,
    update_dependency_check_time, mark_error_resolved, run_select_query,
)
from metadata.incident_metadata import get_playbook
from human_loop.approval_handler import request_approval

init(autoreset=True)

# ═══════════════════════════════════════════════════════════════════════════
# LLM CONFIG
# ═══════════════════════════════════════════════════════════════════════════

def get_llm_config():
    api_key = os.getenv("OPENAI_API_KEY", "your-openai-api-key-here")
    return {
        "config_list": [
            {
                "model": "gpt-4o",   # swap to gpt-5 when available on your key
                "api_key": api_key,
            }
        ],
        "temperature": 0.1,
        "timeout": 120,
    }


# ═══════════════════════════════════════════════════════════════════════════
# TOOL REGISTRATION — functions AutoGen agents can call
# ═══════════════════════════════════════════════════════════════════════════

TOOL_MAP = {
    # ── Read tools ──────────────────────────────────────────────
    "get_incident":                get_incident,
    "get_app_by_id":               get_app_by_id,
    "get_app_metrics":             get_app_metrics,
    "get_app_configs":             get_app_configs,
    "get_config_by_key":           get_config_by_key,
    "get_error_logs":              get_error_logs,
    "get_deployments":             get_deployments,
    "get_service_dependencies":    get_service_dependencies,
    "get_audit_logs":              get_audit_logs,
    "get_stale_dependency_checks": get_stale_dependency_checks,
    "run_select_query":            run_select_query,
    # ── Write proposal tools ─────────────────────────────────────
    "propose_config_update":       propose_config_update,
    "propose_app_status_update":   propose_app_status_update,
    "propose_deployment_rollback": propose_deployment_rollback,
    # ── Execution tools (post-approval) ─────────────────────────
    "execute_approved_proposal":   execute_approved_proposal,
    "update_incident_status":      update_incident_status,
    "write_audit_log":             write_audit_log,
    "update_dependency_check_time":update_dependency_check_time,
    "mark_error_resolved":         mark_error_resolved,
}


def execute_tool(tool_name: str, tool_args: dict) -> str:
    """Execute a tool by name with given args. Used by the executor proxy."""
    fn = TOOL_MAP.get(tool_name)
    if not fn:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    try:
        return fn(**tool_args)
    except Exception as e:
        return json.dumps({"error": f"Tool execution error: {str(e)}"})


# ═══════════════════════════════════════════════════════════════════════════
# PIPELINE — runs one incident through all agents
# ═══════════════════════════════════════════════════════════════════════════

class IncidentPipeline:
    """
    Orchestrates the full agentic pipeline for a single incident.
    Uses AutoGen GroupChat with 4 agents + a UserProxy for tool execution.
    """

    def __init__(self, inc_id: str):
        self.inc_id = inc_id
        self.llm_config = get_llm_config()
        self.proposals_pending = []      # holds proposals awaiting approval
        self.resolution_summary = ""

    def _print_header(self, incident: dict):
        print("\n" + "═" * 65)
        print(f"{Fore.CYAN} INCIDENT PIPELINE STARTED{Style.RESET_ALL}")
        print(f"   ID:       {incident['inc_id']}")
        print(f"   Title:    {incident['title']}")
        print(f"   Priority: {Fore.RED if incident['priority'] in ('P1','P2') else Fore.YELLOW}{incident['priority']}{Style.RESET_ALL}")
        print(f"   Type:     {incident['incident_type']}")
        print("═" * 65 + "\n")

    def run(self):
        # ── 1. Load incident ────────────────────────────────────────────
        raw = json.loads(get_incident(self.inc_id))
        if not raw.get("rows"):
            print(f"{Fore.RED} Incident {self.inc_id} not found.{Style.RESET_ALL}")
            return

        incident = raw["rows"][0]
        self._print_header(incident)

        # ── 2. Load playbook ────────────────────────────────────────────
        playbook = get_playbook(incident["incident_type"])

        # ── 3. Build system context ─────────────────────────────────────
        incident_context = json.dumps(incident, indent=2, default=str)
        playbook_context = json.dumps(playbook, indent=2)

        # ── 4. Define agents ────────────────────────────────────────────

        # Orchestrator: reads incident + playbook, writes the investigation plan
        orchestrator = autogen.AssistantAgent(
            name="Orchestrator",
            llm_config=self.llm_config,
            system_message=f"""You are the Orchestrator Agent for an Application Management Support system.

                Your job:
                1. Read the incident details and the resolution playbook carefully.
                2. Delegate investigation tasks to the SQL Agent by telling it exactly what queries to run.
                3. After SQL Agent reports findings, tell the Resolver Agent what action to take.
                4. Ensure the VMOne Agent closes the incident properly.
                5. Keep the conversation focused and efficient.

                INCIDENT:
                {incident_context}

                RESOLUTION PLAYBOOK:
                {playbook_context}

                Rules:
                - Always follow the playbook's investigation_steps first, then resolution_steps.
                - If the playbook says requires_human_approval=true, ensure the Resolver creates a proposal and STOPS for human approval.
                - Do not skip steps.
                - Be concise — give clear instructions to each agent.
                - End the conversation by saying PIPELINE_COMPLETE once VMOne confirms resolution.
                """,
        )

        # SQL Agent: executes all read queries
        sql_agent = autogen.AssistantAgent(
            name="SQLAgent",
            llm_config=self.llm_config,
            system_message=f"""You are the SQL Investigation Agent.

                    Your job:
                    - Execute database queries using the available tools to investigate the incident.
                    - Report your findings clearly and concisely.
                    - Do NOT make any changes to the database — only read operations.
                    - After each query, summarize what you found in plain English.

                    Available READ tools:
                    - get_incident(inc_id)
                    - get_app_by_id(app_id)
                    - get_app_metrics(app_id)
                    - get_app_configs(app_id)
                    - get_config_by_key(app_id, config_key)
                    - get_error_logs(app_id)
                    - get_deployments(app_id, limit)
                    - get_service_dependencies(app_id)
                    - get_audit_logs(inc_id, table_name, record_id)
                    - get_stale_dependency_checks(hours)
                    - run_select_query(sql, params)

                    Incident context:
                    - inc_id: {incident['inc_id']}
                    - affected_app_id: {incident['affected_app_id']}
                    - incident_type: {incident['incident_type']}
                    - affected_table: {incident['affected_table']}

                    Always call tools to get real data. Never guess or fabricate results.
                    """,
        )

        # Resolver Agent: interprets findings, proposes or executes fixes
        resolver = autogen.AssistantAgent(
            name="ResolverAgent",
            llm_config=self.llm_config,
            system_message=f"""You are the Resolver Agent for Application Management Support.

                Your job:
                - Interpret the SQL Agent's findings.
                - Follow the playbook's resolution_steps exactly.
                - For any data change, use the proposal tools — NEVER write raw SQL updates yourself.
                - If a proposal requires human approval, call the proposal tool and then output:
                AWAITING_HUMAN_APPROVAL: <proposal_json>
                This signals the system to pause and request human input.
                - After approval is granted, call execute_approved_proposal with the proposal JSON and approver name.
                - For auto-resolvable issues: execute changes directly without approval.
                - Always explain what you're doing and why.

                Available WRITE tools:
                - propose_config_update(app_id, config_key, new_value, reason)
                - propose_app_status_update(app_id, new_status, reason)
                - propose_deployment_rollback(app_id, target_version, reason)
                - execute_approved_proposal(proposal_json, approved_by, inc_id)
                - mark_error_resolved(log_id)
                - update_dependency_check_time(dep_id)
                - write_audit_log(inc_id, action_type, table_name, record_id, old_value, new_value, performed_by)

                Playbook for this incident:
                {playbook_context}

                Incident ID: {incident['inc_id']}
                Requires human approval: {playbook.get('requires_human_approval', False)}
                """,
        )

        # VMOne Agent: closes the incident and writes resolution
        vmone = autogen.AssistantAgent(
            name="VMOneAgent",
            llm_config=self.llm_config,
            system_message=f"""You are the VMOne Agent — the ticketing system updater.

                Your job:
                - After the Resolver Agent completes its work, update the incident status.
                - Write clear, professional resolution notes summarizing:
                * Root cause identified
                * Actions taken
                * Whether human approval was involved
                * Current state of the system
                - Use update_incident_status(inc_id, status, resolution_notes) to close the incident.
                - Valid statuses: resolved, escalated, closed
                - Use 'escalated' if the Resolver could not fix the issue or human rejected the change.
                - Use 'resolved' if the issue was fixed (or root cause documented for auto-resolvable).

                Available tools:
                - update_incident_status(inc_id, status, resolution_notes)
                - write_audit_log(inc_id, action_type, table_name, record_id, old_value, new_value, performed_by)

                Incident ID: {incident['inc_id']}
                """,
        )

        # UserProxy: executes tool calls on behalf of agents
        user_proxy = autogen.UserProxyAgent(
            name="ToolExecutor",
            human_input_mode="NEVER",
            max_consecutive_auto_reply=30,
            is_termination_msg=lambda msg: "PIPELINE_COMPLETE" in (msg.get("content") or ""),
            code_execution_config=False,
            default_auto_reply="",
        )

        # ── 5. Register tools with proxy ────────────────────────────────
        for tool_name, fn in TOOL_MAP.items():
            user_proxy.register_function(
                function_map={tool_name: fn}
            )

        # ── 6. Build GroupChat ──────────────────────────────────────────
        groupchat = autogen.GroupChat(
            agents=[user_proxy, orchestrator, sql_agent, resolver, vmone],
            messages=[],
            max_round=40,
            speaker_selection_method="auto",
        )

        manager = autogen.GroupChatManager(
            groupchat=groupchat,
            llm_config=self.llm_config,
            is_termination_msg=lambda msg: "PIPELINE_COMPLETE" in (msg.get("content") or ""),
        )

        # ── 7. Intercept human approval mid-conversation ────────────────
        # We wrap the manager's receive to catch AWAITING_HUMAN_APPROVAL signals
        original_receive = manager.receive

        def intercepting_receive(message, sender, request_reply=None, silent=False):
            content = message.get("content") or ""
            if "AWAITING_HUMAN_APPROVAL:" in content:
                # Extract the proposal JSON from the message
                try:
                    marker = "AWAITING_HUMAN_APPROVAL:"
                    proposal_json = content.split(marker, 1)[1].strip()
                    # Find first { to start of JSON
                    start = proposal_json.find("{")
                    if start >= 0:
                        proposal_json = proposal_json[start:]
                    # Find matching closing brace
                    brace_count = 0
                    end = 0
                    for i, c in enumerate(proposal_json):
                        if c == "{":
                            brace_count += 1
                        elif c == "}":
                            brace_count -= 1
                            if brace_count == 0:
                                end = i + 1
                                break
                    proposal_json = proposal_json[:end]

                    approved, approver = request_approval(
                        proposal_json,
                        context=f"Incident: {self.inc_id} — {incident['title']}"
                    )

                    if approved:
                        # Execute the approved proposal
                        result = execute_approved_proposal(proposal_json, approver, self.inc_id)
                        # Inject approval result back into conversation
                        approval_message = {
                            "role": "user",
                            "content": f"Human approved the change. Approver: {approver}. Execution result: {result}. Please continue with the remaining resolution steps.",
                        }
                        groupchat.messages.append(approval_message)
                    else:
                        rejection_message = {
                            "role": "user",
                            "content": f"Human REJECTED the proposed change. Reason: {approver}. Please update the incident as escalated and notify the team.",
                        }
                        groupchat.messages.append(rejection_message)

                except Exception as e:
                    print(f"{Fore.RED}⚠️  Could not parse approval proposal: {e}{Style.RESET_ALL}")

            return original_receive(message, sender, request_reply, silent)

        manager.receive = intercepting_receive

        # ── 8. Kick off the conversation ────────────────────────────────
        print(f"{Fore.GREEN}🤖 Starting agent pipeline...{Style.RESET_ALL}\n")

        initial_message = f"""
                New incident has arrived. Please begin investigation and resolution.

                Incident ID: {incident['inc_id']}
                Title: {incident['title']}
                Description: {incident['description']}
                Priority: {incident['priority']}
                Incident Type: {incident['incident_type']}
                Affected App ID: {incident['affected_app_id']}
                Affected Table: {incident['affected_table']}

                The playbook for incident type '{incident['incident_type']}' has been loaded into your context.
                Orchestrator: please begin by instructing the SQL Agent on what to investigate.
                """

        user_proxy.initiate_chat(
            manager,
            message=initial_message,
            clear_history=True,
        )

        # ── 9. Print final summary ──────────────────────────────────────
        final_incident = json.loads(get_incident(self.inc_id))
        if final_incident.get("rows"):
            inc = final_incident["rows"][0]
            print("\n" + "═" * 65)
            print(f"{Fore.GREEN}✅ PIPELINE COMPLETE{Style.RESET_ALL}")
            print(f"   Incident:  {inc['inc_id']}")
            print(f"   Status:    {Fore.GREEN if inc['status'] == 'resolved' else Fore.RED}{inc['status']}{Style.RESET_ALL}")
            print(f"   Resolved:  {inc['resolved_at'] or 'N/A'}")
            if inc['resolution_notes']:
                print(f"\n   {Fore.CYAN}Resolution Notes:{Style.RESET_ALL}")
                for line in inc['resolution_notes'].split('\n'):
                    print(f"   {line}")
            print("═" * 65 + "\n")
