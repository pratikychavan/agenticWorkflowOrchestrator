"""
Management command to activate an agent.

Usage:
    python manage.py activate_agent <agent_id>
"""

from django.core.management.base import BaseCommand, CommandError
from agents.models import Agent
from agents.services import AgentActivationService, AgentValidationError


class Command(BaseCommand):
    help = 'Activate an agent for execution'

    def add_arguments(self, parser):
        parser.add_argument('agent_id', type=str, help='UUID of the agent to activate')

    def handle(self, *args, **options):
        agent_id = options['agent_id']

        try:
            agent = Agent.objects.get(id=agent_id)
        except Agent.DoesNotExist:
            raise CommandError(f'Agent {agent_id} does not exist')

        self.stdout.write(f'Activating agent: {agent.name} ({agent_id})')

        try:
            AgentActivationService.activate_agent(agent)
            self.stdout.write(self.style.SUCCESS(f'✓ Agent {agent.name} activated successfully'))
            
            # Show materialized spec summary
            spec = agent.materialized_spec
            self.stdout.write(f'\nMaterialized spec:')
            self.stdout.write(f'  Planner model: {spec["planner"]["model"]}')
            self.stdout.write(f'  Max steps: {spec["planner"]["max_steps"]}')
            self.stdout.write(f'  Tools: {len(spec["tools"])}')
            for tool in spec['tools']:
                self.stdout.write(f'    - {tool["name"]} (v{tool["version"]})')
                
        except AgentValidationError as e:
            raise CommandError(f'Failed to activate agent: {e}')
