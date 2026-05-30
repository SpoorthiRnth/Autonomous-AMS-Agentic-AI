"""
approval_handler.py
───────────────────
Handles human-in-the-loop approval for any proposed write operations.
Pauses the pipeline, presents the proposal clearly, and waits for input.
"""

import json
from colorama import Fore, Style, init

init(autoreset=True)


def request_approval(proposal_json: str, context: str = "") -> tuple[bool, str]:
    """
    Present a proposal to the human operator and wait for approval/rejection.

    Returns:
        (approved: bool, approver_name: str)
    """
    try:
        proposal = json.loads(proposal_json)
    except Exception:
        proposal = {"raw": proposal_json}

    print("\n" + "═" * 65)
    print(f"{Fore.YELLOW}⏸️  HUMAN APPROVAL REQUIRED{Style.RESET_ALL}")
    print("═" * 65)

    if context:
        print(f"{Fore.CYAN}Context:{Style.RESET_ALL} {context}")
        print()

    proposal_type = proposal.get("proposal_type", "unknown")

    if proposal_type == "config_update":
        print(f"  {Fore.WHITE}Action:{Style.RESET_ALL}       Update Configuration")
        print(f"  {Fore.WHITE}App ID:{Style.RESET_ALL}       {proposal.get('app_id')}")
        print(f"  {Fore.WHITE}Config Key:{Style.RESET_ALL}   {proposal.get('config_key')}")
        print(f"  {Fore.RED}Current:{Style.RESET_ALL}      {proposal.get('current_value')}")
        print(f"  {Fore.GREEN}Proposed:{Style.RESET_ALL}     {proposal.get('proposed_value')}")
        print(f"  {Fore.WHITE}Reason:{Style.RESET_ALL}       {proposal.get('reason')}")

    elif proposal_type == "app_status_update":
        print(f"  {Fore.WHITE}Action:{Style.RESET_ALL}       Update Application Status")
        print(f"  {Fore.WHITE}App:{Style.RESET_ALL}          {proposal.get('app_name')} (ID: {proposal.get('app_id')})")
        print(f"  {Fore.RED}Current Status:{Style.RESET_ALL} {proposal.get('current_status')}")
        print(f"  {Fore.GREEN}Proposed Status:{Style.RESET_ALL} {proposal.get('proposed_status')}")
        print(f"  {Fore.WHITE}Reason:{Style.RESET_ALL}       {proposal.get('reason')}")

    elif proposal_type == "deployment_rollback":
        print(f"  {Fore.WHITE}Action:{Style.RESET_ALL}       Deployment Rollback")
        print(f"  {Fore.WHITE}App:{Style.RESET_ALL}          {proposal.get('app_name')} (ID: {proposal.get('app_id')})")
        print(f"  {Fore.RED}Current Version:{Style.RESET_ALL} {proposal.get('current_version')}")
        print(f"  {Fore.GREEN}Rollback To:{Style.RESET_ALL}  {proposal.get('target_version')}")
        print(f"  {Fore.WHITE}Reason:{Style.RESET_ALL}       {proposal.get('reason')}")

    else:
        print(f"  {Fore.WHITE}Proposal:{Style.RESET_ALL}")
        for k, v in proposal.items():
            if k != "sql_to_execute":
                print(f"    {k}: {v}")

    print()
    print(f"  {Fore.CYAN}SQL to execute:{Style.RESET_ALL}")
    sqls = proposal.get("sql_to_execute", [])
    if isinstance(sqls, str):
        sqls = [sqls]
    for sql in sqls:
        print(f"    {Fore.WHITE}{sql}{Style.RESET_ALL}")

    print()
    print("═" * 65)

    while True:
        response = input(
            f"{Fore.YELLOW}  ➤ Approve this change? (yes/no): {Style.RESET_ALL}"
        ).strip().lower()

        if response in ("yes", "y"):
            approver = input(
                f"{Fore.YELLOW}  ➤ Enter your name/ID for audit log: {Style.RESET_ALL}"
            ).strip() or "operator"
            print(f"\n{Fore.GREEN}  ✅ Approved by: {approver}{Style.RESET_ALL}")
            print("═" * 65 + "\n")
            return True, approver

        elif response in ("no", "n"):
            reason = input(
                f"{Fore.YELLOW}  ➤ Reason for rejection (optional): {Style.RESET_ALL}"
            ).strip() or "Rejected by operator"
            print(f"\n{Fore.RED}  ❌ Rejected: {reason}{Style.RESET_ALL}")
            print("═" * 65 + "\n")
            return False, reason

        else:
            print(f"{Fore.RED}  Please enter 'yes' or 'no'.{Style.RESET_ALL}")
