"""
main.py
───────
Entry point for the App Management Agentic AI system.

Usage:
    python main.py                        # runs all open incidents
    python main.py --inc INC0001          # runs a specific incident
    python main.py --priority P1          # runs only P1 incidents
    python main.py --list                 # lists all open incidents
    python main.py --setup                # (re)creates the database
"""

import argparse
import json
import os
import sys
from colorama import Fore, Style, init

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

init(autoreset=True)


def setup_database():
    from database.setup_db import init_db
    init_db()


def list_incidents(priority=None):
    from tools.sql_tools import get_open_incidents
    raw = json.loads(get_open_incidents(priority))
    incidents = raw.get("rows", [])
    if not incidents:
        print(f"{Fore.YELLOW}No open incidents found.{Style.RESET_ALL}")
        return

    print(f"\n{'═'*75}")
    print(f"{'ID':<10} {'PRI':<5} {'TYPE':<30} {'TITLE':<40}")
    print(f"{'─'*75}")
    for inc in incidents:
        color = Fore.RED if inc['priority'] in ('P1', 'P2') else Fore.YELLOW
        print(f"{inc['inc_id']:<10} {color}{inc['priority']:<5}{Style.RESET_ALL} "
              f"{inc['incident_type']:<30} {inc['title'][:40]}")
    print(f"{'═'*75}\n")
    print(f"Total: {len(incidents)} open incidents\n")


def run_incident(inc_id: str):
    from agents.agents import IncidentPipeline
    pipeline = IncidentPipeline(inc_id)
    pipeline.run()


def run_all_incidents(priority=None):
    from tools.sql_tools import get_open_incidents
    raw = json.loads(get_open_incidents(priority))
    incidents = raw.get("rows", [])

    if not incidents:
        print(f"{Fore.YELLOW}No open incidents to process.{Style.RESET_ALL}")
        return

    print(f"\n{Fore.CYAN}Found {len(incidents)} open incident(s) to process.{Style.RESET_ALL}\n")

    for i, inc in enumerate(incidents, 1):
        print(f"\n{'━'*65}")
        print(f"{Fore.CYAN}Processing {i}/{len(incidents)}: {inc['inc_id']}{Style.RESET_ALL}")
        print(f"{'━'*65}")

        run_incident(inc["inc_id"])

        if i < len(incidents):
            response = input(
                f"\n{Fore.YELLOW}➤ Continue to next incident? (yes/no/quit): {Style.RESET_ALL}"
            ).strip().lower()
            if response in ("no", "n", "quit", "q"):
                print(f"{Fore.YELLOW}Stopping pipeline.{Style.RESET_ALL}")
                break


def main():
    parser = argparse.ArgumentParser(
        description="App Management Agentic AI — AutoGen + GPT-5"
    )
    parser.add_argument("--setup",    action="store_true",  help="(Re)create and seed the database")
    parser.add_argument("--list",     action="store_true",  help="List all open incidents")
    parser.add_argument("--inc",      type=str,             help="Run pipeline for a specific incident ID")
    parser.add_argument("--priority", type=str,             help="Filter by priority: P1, P2, P3, P4")
    parser.add_argument("--all",      action="store_true",  help="Run all open incidents")

    args = parser.parse_args()

    # ── Check for OpenAI API key ────────────────────────────────────────
    if not os.getenv("OPENAI_API_KEY") and not args.setup and not args.list:
        print(f"\n{Fore.RED}⚠️  OPENAI_API_KEY environment variable not set.{Style.RESET_ALL}")
        print("  Set it with: export OPENAI_API_KEY=your-key-here\n")
        sys.exit(1)

    # ── Check database exists (unless setup) ───────────────────────────
    db_path = os.path.join(os.path.dirname(__file__), "database", "app_management.db")
    if not os.path.exists(db_path) and not args.setup:
        print(f"\n{Fore.YELLOW}⚠️  Database not found. Running setup first...{Style.RESET_ALL}\n")
        setup_database()

    # ── Route commands ──────────────────────────────────────────────────
    if args.setup:
        setup_database()

    elif args.list:
        list_incidents(args.priority)

    elif args.inc:
        run_incident(args.inc.upper())

    elif args.all or args.priority:
        run_all_incidents(args.priority)

    else:
        # Default: interactive mode
        print(f"\n{Fore.CYAN}{'═'*65}")
        print(" APP MANAGEMENT AGENTIC AI")
        print(f" AutoGen + GPT-4o  |  SQLite  |  Human-in-the-Loop")
        print(f"{'═'*65}{Style.RESET_ALL}\n")

        print("Options:")
        print("  1. List open incidents")
        print("  2. Run a specific incident")
        print("  3. Run all P1 incidents")
        print("  4. Run all open incidents")
        print("  5. Reset database")
        print("  6. Exit\n")

        choice = input(f"{Fore.YELLOW}➤ Choose (1-6): {Style.RESET_ALL}").strip()

        if choice == "1":
            list_incidents()
        elif choice == "2":
            list_incidents()
            inc_id = input(f"{Fore.YELLOW}➤ Enter Incident ID: {Style.RESET_ALL}").strip().upper()
            run_incident(inc_id)
        elif choice == "3":
            run_all_incidents("P1")
        elif choice == "4":
            run_all_incidents()
        elif choice == "5":
            confirm = input(f"{Fore.RED}⚠️  This will delete all data. Confirm? (yes/no): {Style.RESET_ALL}").strip().lower()
            if confirm in ("yes", "y"):
                setup_database()
        elif choice == "6":
            print("Exiting.")
        else:
            print(f"{Fore.RED}Invalid choice.{Style.RESET_ALL}")


if __name__ == "__main__":
    main()
