"""Teams -> AWS read-only assistant (Phase 1).

Package layout:
    config        — load .env, expose typed settings
    authz         — email/UPN allow-list (the "who")
    llm           — LiteLLM abstraction (the "brain"; decides only)
    tools_schema  — tool definitions handed to the LLM
    aws_tools     — boto3 read implementations (the "hands"; only our code runs these)
    orchestrator  — glue: LLM decides -> our code executes -> final answer
    formatter     — AWS output -> Teams-readable text
    handler       — Teams message handler wiring
    audit         — structured per-request logging
"""
