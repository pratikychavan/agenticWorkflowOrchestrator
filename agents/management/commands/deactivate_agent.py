"""
Management command to deactivate an agent.

Usage:
    python manage.py deactivate_agent <agent_id>
"""

from django.core.management.base import BaseCommand, CommandError
from agents.models import Agent
from agents.services import AgentActivationService, AgentValidationError


class Command(BaseCommand):
    help = 'Deactivate an agent'

    def add_arguments(self, parser):
        parser.add_argument('agent_id', type=str, help='UUID of the agent to deactivate')

    def handle(self, *args, **options):
        agent_id = options['agent_id']

        try:
            agent = Agent.objects.get(id=agent_id)
        except Agent.DoesNotExist:
            raise CommandError(f'Agent {agent_id} does not exist')

        if not agent.is_active:
            self.stdout.write(self.style.WARNING(f'Agent {agent.name} is already inactive'))
            return

        self.stdout.write(f'Deactivating agent: {agent.name} ({agent_id})')

        try:
            AgentActivationService.deactivate_agent(agent)
            self.stdout.write(self.style.SUCCESS(f'✓ Agent {agent.name} deactivated successfully'))
            self.stdout.write('Agent configuration can now be modified.')
            
        except AgentValidationError as e:
            raise CommandError(f'Failed to deactivate agent: {e}')
