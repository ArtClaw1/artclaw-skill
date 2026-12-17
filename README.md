# ARTCLAW AI Creative Suite

Use [ARTCLAW](https://artclaw.com/) through conversation to discover creative capabilities and execute workflows. A single task uses one node; multi-step requests connect nodes in the same workflow.

## Setup

Install this repository as a Skill in your agent. Set `ARTCLAW_API_KEY` to a key created in [ARTCLAW settings](https://artclaw.com/settings), or configure it locally:

```bash
python3 scripts/artclaw.py config-init --api-key "vk_..."
python3 scripts/artclaw.py verify-key
```

Requires Python 3.8+ and `requests`. Follow [SKILL.md](SKILL.md) and the platform adapter for OpenClaw, Claude Code, Hermes or a generic CLI environment.

## Usage

Describe the outcome. The agent discovers available nodes and current parameters online, validates a DSL workflow, and submits it.

```bash
python3 scripts/artclaw.py workflow guide
python3 scripts/artclaw.py nodes search --query "image"
python3 scripts/artclaw.py nodes describe <node_type>
python3 scripts/artclaw.py workflow validate --dsl-file task.yaml --inputs '{}'
python3 scripts/artclaw.py workflow run --dsl-file task.yaml --inputs '{}' --no-wait
python3 scripts/artclaw.py jobs status <job_id>
```

Node availability, models and defaults come from the server; model names match Creator. Typed inputs support local media as `@/absolute/path/file`; the server's upload plan is validated before uploading. Dry-run does not upload or generate.

Results preserve named outputs and typed artifacts, including multiple files and structured data. After a timeout, keep tracking the accepted job. For uncertain acceptance recover the original request ID instead of submitting another task.

Team selection uses `--team-id`, then `ARTCLAW_TEAM_ID`, then persisted `teamId`; an authentication-bound team takes precedence on the server.

## Skill updates (since 2.2.0)

After successful authentication, `verify-key` checks the public GitHub main manifest once per 24 hours per installation. No ARTCLAW credentials are sent to GitHub. Newer stable releases within the same major install automatically after checksum verification. A major upgrade or a conflict with local edits produces one notice per version in `skill_update`. The current task can continue. Set `ARTCLAW_AUTO_UPDATE=0` to disable automatic checks and installs.

```bash
python3 scripts/artclaw.py --version            # Show the installed version offline (since 2.3.0)
python3 scripts/artclaw.py check-update         # Check now without installing
python3 scripts/artclaw.py self-update --dry-run # Preview file changes
python3 scripts/artclaw.py self-update          # Explicitly install, including major versions
```

Manual installation can overwrite local changes. Back them up first. Reload the Skill instructions and platform adapter after installation. Older clients need one manual update to enable automatic checks.

## Version 2.1.0

Use `list-voices --model <model>` to find official text-to-speech voices for a discovered model. Use each returned model and speaker together.

The agent reports the settled points with each completed generation. A multi-step workflow has one total in `metadata.points_consumed`. If the charge is unavailable, keep the result and check the same job later with `jobs status <job_id>`.

## Maintenance

Ordinary updates to registered executable nodes, models and parameters are discovered online without synchronizing a business catalog into this Skill. Protocol and platform-adapter changes can still require a release.

Version 2 uses the generic workflow commands exclusively. Deploy the matching workflow API before distributing this client. Previously installed version 1 clients continue to use the retained server APIs; their frozen compatibility fixture is outside the published Skill.
