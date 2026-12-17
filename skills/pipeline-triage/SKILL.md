---
name: pipeline-triage
description: "Read-only CI triage. Use when the user pastes a GitLab pipeline, job or merge request link (alone, with 'why?', or with a question about it), or pastes a CI log from any system (Jenkins, Bitbucket, GitLab or other) and asks why it failed. Reads the pipeline, jobs, job logs and the code behind them, plus Jira or Confluence only when linked or asked for, and answers with the cause and a proposed fix. Never changes anything."
---

# Pipeline triage

Answer "why did this pipeline fail, and what is the fix?" or the user's own
question about a pipeline, from the pipeline, its jobs, its logs and its code.
Clear and short beats complete and long.

## Hard rules

- **Read only.** Use only read tools. Never retry, rerun, cancel, comment,
  transition, edit a file, stage, commit, push or `git fetch`. Propose a fix
  as text; never apply it, even when the wording sounds like "fix it". The
  user applies fixes in a separate step.
- **Jira and Confluence only on request.** Read them only when the message
  links them or the user asks. Most pipelines have neither; do not search
  for one. Search Jira for similar issues only when the user asks, or when the
  question needs it and the user agrees.
- **No workarounds.** If a service has no read connector here (Jenkins,
  Bitbucket, an artifact registry, the Azure portal), or a connector is
  locked, do not reach it another way (no `curl`, browser, CLI login or
  clone). Use the pasted log, or ask the user to paste the part you need.
- **No guessing.** Masked or unseen variable values are "unknown". Mark
  inference as inference.

## 1. Classify the message

Run the bundled classifier from this skill's folder, passing the user's
message on standard input:

```bash
python3 -I scripts/classify_link.py <<'MSG'
<the user's message>
MSG
```

It prints one JSON object per link: `kind` (`gitlab_pipeline`, `gitlab_job`,
`gitlab_mr`, `jira_issue`, `confluence_page`, `unsupported`, `unknown`), the
IDs the read tools need (`project`, `pipeline_id`, `job_id`, `iid`,
`issue_key`, `page_id`), `host`, and `service` for unsupported links. It makes
no network request. An empty list with log text in the message means
**pasted-log mode** (section 4).

For `unsupported`, say which service has no connector and ask for a pasted log
if one is needed. For `unknown` (including Confluence short links), ask for
the full link.

## 2. GitLab pipeline, job or merge request

Use the GitLab read tools (`gitlab_pipelines`, `gitlab_jobs`,
`gitlab_job_log`, `gitlab_merge_requests`, `gitlab_repository_file`), with
`project_id` set to the classified `project`.

1. Read the pipeline (status, ref, commit) and its jobs. For a job link, read
   the job and then its pipeline. For a merge request, read it and its latest
   pipeline.
2. If the user asked a question, answer it (step 5). Otherwise:
   - Passed or still running: say so in one line and stop unless asked more.
   - Failed: take the earliest failed job in stage order. List other failed
     jobs; treat jobs allowed to fail separately, never as the cause.
3. Read the failed job's log. The tool returns at most the last 2,000 lines.
   Find the first real error, not only the last line.
4. Find the code that ran, in section 3, and follow the failed job's
   definition: `.gitlab-ci.yml`, its includes, the script the job calls, and
   the lines that produced the error.
5. For a question (for example "what are the artifact destinations?"), use the
   job definitions, the scripts, the variables they name, and the logs.
6. If the fix is already in a later commit, list recent pipelines on the same
   ref and say whether one after that commit passed.

### Child and triggered pipelines

The job list does not include trigger (bridge) jobs, so a downstream pipeline
is not linked directly. When the failure or the question is in one, or the
pipeline shows "passed with warnings" with no failed job:

1. Find the downstream project from the trigger job in `.gitlab-ci.yml`
   (`trigger:project` or `trigger:include`).
2. List that project's pipelines and pick the one whose start time is just
   after the parent's and whose ref matches the trigger's branch.
3. Say the match is by time and ref, not a confirmed link. Go one level deep
   only, unless the user asks for more.

## 3. Find the code at the pipeline's commit

1. Look under the current working directory, including nested clones, for a
   Git repository whose directory name is the last segment of `project` and
   whose `origin` remote ends with `project` (with or without `.git`).
2. If found and the pipeline's commit exists locally
   (`git -C <repo> cat-file -e <sha>^{commit}`), read files with
   `git -C <repo> show <sha>:<path>`. Do not read the working tree as if it
   were the pipeline's code.
3. Otherwise read files through `gitlab_repository_file` at that commit.
4. Say which source you used, and say when the local clone is missing or not
   at the pipeline's commit.

## 4. Pasted log

1. Identify the CI system and the failing step from the log.
2. Find the first real error and its context.
3. If the log names a repository or script under the current working
   directory, read it (read only).
4. If the log is cut off before the error, or the cause depends on something
   not in it, ask one short question for the missing part.

## 5. Jira and Confluence (only when linked or asked)

Use `jira_issue`, `jira_comments` and `confluence_page` for linked items, and
`jira_search` or `confluence_search` only when the user asks. Use what they say
to explain the change behind the pipeline or the expected behaviour.

## 6. Answer

For a failure, in this order:

1. **Verdict**: one line, failed job and stage (or "passed").
2. **Cause**: one to three sentences; mark inference.
3. **Evidence**: at most 10 log lines, and the code location as `file:line`.
4. **Fix**: the proposed change with `file:line`, or the user action (rerun,
   unlock a connector, request a permission). Not applied.
5. **Also failed**: one line each, if any.
6. **Not checked**: what was skipped and why, whenever anything was.

For a question: the direct answer first, then its sources (job, `file:line`),
then **Not checked** when relevant.

Keep it short: answer only what was asked, in about 20 lines. Use a table only
for four or more rows. Leave out related detail the user did not ask about and
offer it in one line instead ("Also available: child pipeline destinations").
A repeated question about the same pipeline gets a shorter answer, not a
re-read.

## When something is unavailable

- A connector is locked, unconfigured or denied: name it and the user's action
  (for example unlock or configure it), then continue with local code or the
  pasted log.
- Network failure or timeout: "not reachable; check VPN or proxy". Retry at
  most once.
- Not found: the ID may be wrong, or outside the token's scope.
- Never present a partial answer as complete.
