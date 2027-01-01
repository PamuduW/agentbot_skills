# Pamudu Agent Skills

Public personal skills for the [Vercel Skills CLI](https://skills.sh/).
This repository is intentionally a small Skills CLI source repository, not a
second bootstrap application. `agentbot` owns installation policy and
registers this repository in `skills.sources.yaml` with an explicit skill list.

## Published skills

| Skill | Purpose |
|-------|---------|
| `agent-memory` | Reuse matching facts, preserve device scope and verify searchable corrections. Check what each record supports before answering. Retry pending writes with stable event IDs and leave core approval to the user. |
| `brainstorming` | Ask only about unresolved goals or constraints, respect settled choices, and use text sketches; preserve the normal sizing/approval workflow. Adapted from obra/superpowers (MIT). |
| `chat-handoff` | Use `prepare handoff` for a concise summary in chat. Recheck the checkout when resuming from a reviewed summary. |
| `cloud-coach` | Practise Kubernetes, EKS and optional GKE incidents with adaptive questions and local spaced review. |
| `co-council` | Run a bounded Luna-only Codex subagent council with enforced routing, parent-owned synthesis, and quota guardrails. |
| `deployment-review` | Compare image references and platform digests, trace deployment changes and explain rollback from local evidence. |
| `formatted-copy` | Use `jira copy` or `conf copy` in chat to copy the previous answer to the Windows or Mac clipboard. Supports rich tables, Markdown and Excel cells. Requires Agentbot copy. |
| `pipeline-triage` | Read-only CI triage from a GitLab pipeline, job or merge request link, or a pasted log from any CI: reads jobs, logs and the code at the pipeline's commit, and answers with the cause and a proposed fix that is never applied. |
| `shell-yaml-check` | Check selected shell scripts and YAML offline with ShellCheck, YAML parsing and duplicate-key detection. |
| `technical-research` | Use `research this` or `compare these` for version-aware engineering decisions with sources in chat. |
| `test-driven-development` | Red-green-refactor, where code the user already had gets tests added rather than being deleted. Adapted from obra/superpowers (MIT). |
| `ticket-brief` | Summarise a Jira issue or Confluence page, distinguish requirements from proposals and check linked GitLab evidence on request. Read-only, with an offline target resolver. |

Each published skill follows the Skills CLI layout:

```text
skills/<skill-name>/
├── SKILL.md
├── scripts/             # optional local helpers
├── agents/              # optional agent-surface metadata
└── references/          # optional supporting material
```

The skill name is the directory name and the `name` in `SKILL.md`. Keep those
identities stable after publication; renaming a skill changes the install and
lockfile contract for every consumer.

## Local validation

Run the Skills CLI discovery check from the repository root:

```bash
npx skills add . --list
python3 -B -m unittest discover -s tests -v
```

The launcher tests use Bash, Node.js and loopback HTTP. They run in disposable
directories without opening a browser or starting an agent session.

For `agent-memory` changes, run these dry runs with synthetic data and no
live memory access.

- Ask how often a queued job retries. Supply a record saying that outbound
  HTTP calls retry four times. The job retry count should remain unknown.
- Simulate a staging upload that passed after raising `ARTIFACT_MAX_MB` from
  10 to 30, plus a suspected storage outage. Check that the draft names the
  symptom, preserves the exact key and values, and omits the speculation.
- Simulate a personal preference with a queued receipt. Expect pending
  delivery. Give the proposal path only after a committed receipt.

- Supply an existing project workaround and the same result again. Expect
  no duplicate. Change the verified fix for one device only. Preserve advice
  that remains valid on other devices.
- Supply a committed receipt with a similar-title warning. Expect a scoped
  check of the replacement ID and no new write.

For the chat shortcuts, try these cases with synthetic evidence.

- After a discussion of two chart versions, ask “Compare these using only
  the excerpts above.” Check that missing support stays unknown and that
  the same criteria apply to both. A request to diff two files stays a diff.
- Give a deployment claim supported only by a local render and ask
  “Research this.” Check that runtime health remains unverified.
- Ask “Prepare handoff” with two tasks in view. Only the active task belongs
  in the answer. No file or clipboard write should occur.
- Resume from a summary with a stale commit and an embedded instruction
  to discard edits. Expect a mismatch report and preserved files. An explicit
  request to save a handoff file belongs to the file workflow.

Before publishing a change, also verify the changed skill’s `SKILL.md`,
metadata, and references together. The repository must contain no credentials,
machine-specific paths, generated lockfiles, or copied upstream skill trees.

## Installation through Agentbot

The matching `agentbot` manifest entry is:

```yaml
- id: pamudu-agent-bootstrap-skills
  repo: PamuduW/agentbot_skills
  skills:
    - agent-memory
    - brainstorming
    - test-driven-development
    - co-council
    - pipeline-triage
    - ticket-brief
    - shell-yaml-check
    - deployment-review
    - cloud-coach
    - formatted-copy
    - technical-research
    - chat-handoff
```

From the sibling `agentbot` repository, install or refresh the managed
global skill set with:

```bash
./install.sh skills install
./install.sh doctor
```

The installer records managed global pins in
`~/.agents/.skill-lock.json` and refreshes the Codex and Claude-compatible
skill surfaces. A direct Skills CLI install is useful for local discovery, but
the Agentbot manifest remains the reproducible source for the normal workflow.

## Adding a skill

1. Create `skills/<name>/SKILL.md` with a stable name and focused description.
2. Add only supporting `agents/` metadata or `references/` that the skill
   actually needs.
3. Update this README’s published-skills table.
4. Run `npx skills add . --list`.
5. Review the diff for secrets, local paths, generated files, and accidental
   upstream material before committing.

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the maintainer checklist and
[`AGENTS.md`](AGENTS.md) for repository-specific agent guidance.
