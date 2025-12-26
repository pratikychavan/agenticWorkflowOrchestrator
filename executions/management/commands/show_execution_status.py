"""
Management command to show execution status.

Usage:
    python manage.py show_execution_status <agent_run_id>
"""

from django.core.management.base import BaseCommand, CommandError
from executions.models import AgentRun, StateTransition
from django.utils import timezone


class Command(BaseCommand):
    help = 'Show detailed status of an agent run'

    def add_arguments(self, parser):
        parser.add_argument('agent_run_id', type=str, help='UUID of the agent run')

    def handle(self, *args, **options):
        agent_run_id = options['agent_run_id']

        try:
            agent_run = AgentRun.objects.get(id=agent_run_id)
        except AgentRun.DoesNotExist:
            raise CommandError(f'Agent run {agent_run_id} does not exist')

        # Basic info
        self.stdout.write(self.style.SUCCESS(f'\n=== Agent Run {agent_run_id} ===\n'))
        self.stdout.write(f'Agent: {agent_run.agent.name}')
        self.stdout.write(f'State: {agent_run.state}')
        self.stdout.write(f'Current step: {agent_run.current_step}/{agent_run.max_steps}')
        self.stdout.write(f'Created: {agent_run.created_at}')
        
        if agent_run.started_at:
            self.stdout.write(f'Started: {agent_run.started_at}')
        if agent_run.finished_at:
            self.stdout.write(f'Finished: {agent_run.finished_at}')
            duration = (agent_run.finished_at - agent_run.started_at).total_seconds()
            self.stdout.write(f'Duration: {duration:.2f} seconds')
        
        if agent_run.last_heartbeat_at:
            age = (timezone.now() - agent_run.last_heartbeat_at).total_seconds()
            self.stdout.write(f'Last heartbeat: {agent_run.last_heartbeat_at} ({age:.0f}s ago)')

        # Input
        self.stdout.write(f'\nInput data:')
        import json
        self.stdout.write(json.dumps(agent_run.input_data, indent=2))

        # Final result
        if agent_run.final_result:
            self.stdout.write(f'\nFinal result:')
            self.stdout.write(json.dumps(agent_run.final_result, indent=2))

        # Error
        if agent_run.error_message:
            self.stdout.write(self.style.ERROR(f'\nError: {agent_run.error_message}'))
            if agent_run.error_details:
                self.stdout.write(json.dumps(agent_run.error_details, indent=2))

        # Tool executions
        tool_executions = agent_run.tool_executions.all().order_by('step_number')
        if tool_executions:
            self.stdout.write(f'\n=== Tool Executions ({tool_executions.count()}) ===\n')
            for tool_exec in tool_executions:
                self.stdout.write(
                    f'Step {tool_exec.step_number}: {tool_exec.tool.name} '
                    f'({tool_exec.state})'
                )
                if tool_exec.state == 'completed' and tool_exec.output_result:
                    self.stdout.write(f'  Result: {json.dumps(tool_exec.output_result)}')
                elif tool_exec.error_message:
                    self.stdout.write(self.style.ERROR(f'  Error: {tool_exec.error_message}'))

        # State transitions
        transitions = StateTransition.objects.filter(
            agent_run=agent_run
        ).order_by('transitioned_at')
        
        if transitions:
            self.stdout.write(f'\n=== State Transitions ({transitions.count()}) ===\n')
            for t in transitions:
                from_state = t.from_state or 'INITIAL'
                self.stdout.write(
                    f'{t.transitioned_at.strftime("%Y-%m-%d %H:%M:%S")}: '
                    f'{from_state} → {t.to_state}'
                )
                if t.reason:
                    self.stdout.write(f'  Reason: {t.reason}')
