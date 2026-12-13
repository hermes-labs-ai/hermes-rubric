# Security

## Report a vulnerability

Email [roli@hermes-labs.ai](mailto:roli@hermes-labs.ai) privately. Include the
package version or commit, installation source, selected backend, and affected
operation. Remove API keys and private input from the report and attachments.
[Hermes Labs security contact](https://hermes-labs.ai/.well-known/security.txt)

Security fixes target the current stable release. Check the latest
[PyPI release](https://pypi.org/project/hermes-rubric/) or
[GitHub release](https://github.com/hermes-labs-ai/hermes-rubric/releases)
for the package or integration you use.

## Where assessment data goes

The selected backend receives prompts that may contain artifact excerpts,
context, evaluation intent, rubric criteria and evidence. The built-in
backends use the endpoints and credentials described in the
[backend guide](docs/BACKENDS.md). Hermes Rubric sends assessment data
directly to the selected backend and does not operate a relay.

- Automatic selection probes Claude Code first. Claude Code uses its
  configured authentication and provider, which can process input remotely.
  Rubric sends prompts through standard input and asks Claude Code to disable
  tools, user-configured MCP, slash commands, and local session persistence.
  With `ANTHROPIC_API_KEY`, it also requests bare mode. Contextual mode can load
  configuration and run hooks. Managed configuration, including MCP, follows
  the organization's policy.
- For a local assessment, explicitly select `ollama-local` with a trusted
  loopback Ollama service and a locally installed model. Check the Ollama
  service's model, network and logging settings before processing sensitive
  input. Rendering a saved assessment does not call a model.
- DashScope, Gemini and OpenAI REST or SDK backends are explicit selections
  that send prompts to their provider. Provider and SDK configuration govern
  processing, logging and retention.
- Installed backend entry points are imported in the Rubric process.
  Install only trusted backend plugins. Their code can access that process's
  environment and filesystem, and the plugin controls data handling.

Treat target paths and context globs as data access grants. Review what files
they select, including links and matching private configuration files, before
sending an assessment to a backend. Assessment reports, receipts and error
output can reveal excerpts, identifiers or paths. Review these outputs before
sharing them or uploading them to CI.

Rubric emits assessment evidence and scores. Integrations that make access,
deployment or policy decisions own those decisions and should account for
partial coverage and provider failure.
