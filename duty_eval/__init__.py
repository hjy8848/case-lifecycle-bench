"""Offline duty evaluator for CaseLifecycleBench.

It reads what a run left behind (final world, full fact log, the agent's trajectory) and works out which
responsibilities the support desk carried, whether it could have known about each, and whether it met it.
It never runs inside the world and nothing it finds is shown to the agent under test.
"""
