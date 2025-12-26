#!/usr/bin/env python
"""
Verification script to check that all components are properly implemented.

This performs sanity checks on:
- Model definitions
- Service implementations
- Runtime components
- Safety validators
- Observability tools
"""

import os
import sys
import importlib
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'agenticworkflows.settings')
django.setup()

def check_module(module_name, expected_classes):
    """Check if a module has expected classes."""
    try:
        module = importlib.import_module(module_name)
        missing = []
        for cls_name in expected_classes:
            if not hasattr(module, cls_name):
                missing.append(cls_name)
        
        if missing:
            print(f"  ✗ {module_name} - Missing: {', '.join(missing)}")
            return False
        else:
            print(f"  ✓ {module_name} - All classes present")
            return True
    except ImportError as e:
        print(f"  ✗ {module_name} - Import error: {e}")
        return False


def verify_implementation():
    """Verify all components are implemented."""
    
    print("\n" + "="*60)
    print("Enterprise Agent Platform - Implementation Verification")
    print("="*60 + "\n")
    
    all_passed = True
    
    # Check models
    print("Checking Models...")
    all_passed &= check_module('organizations.models', ['Organization'])
    all_passed &= check_module('projects.models', ['Project'])
    all_passed &= check_module('tools.models', ['Tool', 'ProjectTool'])
    all_passed &= check_module('agents.models', ['Agent', 'AgentTool'])
    all_passed &= check_module('executions.models', ['AgentRun', 'ToolExecution', 'StateTransition'])
    
    # Check services
    print("\nChecking Control Plane Services...")
    all_passed &= check_module('agents.services', [
        'AgentValidationService',
        'AgentMaterializationService',
        'AgentActivationService',
        'AgentSpecService'
    ])
    all_passed &= check_module('executions.services', [
        'StateTransitionService',
        'AgentRunService',
        'ToolExecutionService'
    ])
    
    # Check runtime components
    print("\nChecking Runtime Components...")
    all_passed &= check_module('runtime.planner', [
        'Planner',
        'PlannerPromptBuilder',
        'PlannerResponseValidator',
        'PlannerClient'
    ])
    all_passed &= check_module('runtime.executors', [
        'ToolExecutor',
        'PythonExecutor',
        'DockerExecutor',
        'RemoteExecutor',
        'ExecutorRegistry'
    ])
    all_passed &= check_module('runtime.agent_runner', ['AgentRunner'])
    
    # Check observability
    print("\nChecking Observability Components...")
    all_passed &= check_module('runtime.observability', [
        'StructuredLogger',
        'MetricsCollector',
        'StuckExecutionDetector',
        'HealthCheck'
    ])
    
    # Check safety
    print("\nChecking Safety Components...")
    all_passed &= check_module('runtime.safety', [
        'InputValidator',
        'ToolAccessValidator',
        'SchemaValidator',
        'ResourceLimits',
        'ImmutabilityGuard'
    ])
    
    # Check sample tools
    print("\nChecking Sample Tools...")
    all_passed &= check_module('runtime.sample_tools', ['add', 'echo'])
    
    # Summary
    print("\n" + "="*60)
    if all_passed:
        print("✓ All components verified successfully!")
        print("="*60)
        print("\nNext steps:")
        print("1. Run migrations: python manage.py migrate")
        print("2. Create sample data: python scripts/create_sample_data.py")
        print("3. Review ARCHITECTURE.md for system design")
        print("4. Review SETUP.md for deployment guide")
        return 0
    else:
        print("✗ Some components are missing or have errors")
        print("="*60)
        print("\nPlease review the errors above and ensure all files are created.")
        return 1


if __name__ == "__main__":
    sys.exit(verify_implementation())
