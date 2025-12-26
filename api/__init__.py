"""
API Layer for Agent Execution Platform

This module implements REST APIs for control-plane operations ONLY.

ARCHITECTURAL BOUNDARIES:
- APIs are for triggering and querying, NOT execution
- Agent execution remains asynchronous and state-driven
- Tool execution remains job-based
- Database is the single source of truth
- No per-step or per-tool API calls

APIs should be used to:
1. Manage agent lifecycle (create, validate, activate)
2. Trigger agent runs
3. Query execution state
4. Bootstrap agent runners with immutable specs

APIs must NOT:
- Execute tools synchronously
- Stream execution steps
- Expose internal executor details
- Bypass the existing service layer
"""
