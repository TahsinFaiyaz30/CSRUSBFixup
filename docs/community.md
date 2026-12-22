# How community triage works

[Issue forms](https://github.com/TahsinFaiyaz30/CSRUSBFixup/issues/new/choose) · [Discussions](https://github.com/TahsinFaiyaz30/CSRUSBFixup/discussions) · [Automation runs](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/triage.yml)

Publish through GitHub as usual. Fill in the prompts, remove any unused lines and leave private information out. The workflow starts **after submission**. It reads the title, description, category, labels and, for pull requests, file names and commit metadata.

| What the check finds | What happens |
| --- | --- |
| Missing details | The bot adds `needs info` and asks for the missing details in one editable thread comment. |
| Shared hardware | A model label and a related link help compare independent results. The thread remains open. |
| Similar wording or another reporter | The bot adds `possible duplicate` and links the closest earlier report for a person to review. |
| Exact repeat | The bot adds `duplicate`, links the earlier open submission and closes the new copy. |
| Pull request | File paths help select labels. The separate build workflow compiles the plugin and runs tests. Triage never merges a change. |

An automatic close requires the same author, submission type, category, matching title and full body after case and whitespace normalization, and a substantive description. A pull request also needs the same head commit and target branch. A report about an already closed item stays open. A fix for an issue is never treated as a duplicate of that issue. The bot does not verify physical hardware claims.

## Correct a decision

Edit the post to add detail. If needed, reopen a thread or ask a maintainer to do so. Only a **new** post can be auto-closed. Subsequent checks update the bot’s own note and can remove provisional labels it applied. A maintainer can add `skip triage` to leave an item untouched.

Manual runs default to preview. An optional number narrows the check. Enabling Apply updates labels only, with no comments or closures. The workflow uses the default branch's [review logic](../.github/automation/triage.py) and the built-in GitHub Actions token. It never executes a contributor’s branch with write access.

Run the [offline fixtures](../.github/automation/test_triage.py) with `python3 -IB .github/automation/test_triage.py`.
