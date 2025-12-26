"""
Management command to detect and mark stuck executions.

Usage:
    python manage.py cleanup_stuck_executions [--mark-failed]
"""

from django.core.management.base import BaseCommand
from runtime.observability import StuckExecutionDetector


class Command(BaseCommand):
    help = 'Detect and optionally mark stuck executions as failed'

    def add_arguments(self, parser):
        parser.add_argument(
            '--mark-failed',
            action='store_true',
            help='Mark stuck executions as failed (default: just list them)'
        )
        parser.add_argument(
            '--agent-timeout',
            type=int,
            default=300,
            help='Agent run timeout in seconds (default: 300)'
        )
        parser.add_argument(
            '--tool-timeout',
            type=int,
            default=600,
            help='Tool execution timeout in seconds (default: 600)'
        )

    def handle(self, *args, **options):
        detector = StuckExecutionDetector(
            agent_run_timeout=options['agent_timeout'],
            tool_execution_timeout=options['tool_timeout']
        )

        self.stdout.write('Scanning for stuck executions...\n')

        stuck_runs = detector.find_stuck_agent_runs()
        stuck_tools = detector.find_stuck_tool_executions()

        if not stuck_runs and not stuck_tools:
            self.stdout.write(self.style.SUCCESS('✓ No stuck executions found'))
            return

        self.stdout.write(self.style.WARNING(
            f'Found {len(stuck_runs)} stuck agent runs and '
            f'{len(stuck_tools)} stuck tool executions\n'
        ))

        # Show details
        if stuck_runs:
            self.stdout.write('Stuck agent runs:')
            for run in stuck_runs:
                self.stdout.write(
                    f'  - {run.id} (agent: {run.agent.name}, '
                    f'last heartbeat: {run.last_heartbeat_at})'
                )

        if stuck_tools:
            self.stdout.write('\nStuck tool executions:')
            for tool_exec in stuck_tools:
                self.stdout.write(
                    f'  - {tool_exec.id} (tool: {tool_exec.tool.name}, '
                    f'last heartbeat: {tool_exec.last_heartbeat_at})'
                )

        # Mark as failed if requested
        if options['mark_failed']:
            self.stdout.write('\nMarking stuck executions as failed...')
            result = detector.mark_stuck_as_failed()
            self.stdout.write(self.style.SUCCESS(
                f'✓ Marked {result["stuck_agent_runs"]} agent runs and '
                f'{result["stuck_tool_executions"]} tool executions as failed'
            ))
        else:
            self.stdout.write('\nRun with --mark-failed to mark them as failed')
