# Hermes Rubric 1.3.2

- Claude Code assessment and availability calls now ask the CLI to disable
  tools, user-configured MCP, slash commands, and local session persistence.
  Assessment prompts use standard input. Update Claude Code if your
  installation lacks the documented CLI flags.
- The built-in OpenAI, Gemini, and DashScope REST backends bind authorization
  to the original request.
- The publishing workflow builds from hash-locked tooling. Verify each wheel
  and source archive with the expected PyPI Trusted Publisher identity.

The [backend guide](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/docs/BACKENDS.md)
describes provider configuration and CLI compatibility. The
[installation guide](https://github.com/hermes-labs-ai/hermes-rubric/blob/v1.3.2/docs/install.md)
shows how to verify artifact provenance.
