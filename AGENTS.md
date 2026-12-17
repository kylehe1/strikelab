# StrikeLab development workflow

- Use Git throughout development. Make meaningful commits at logical milestones with descriptive Conventional Commit messages where appropriate.
- Run relevant tests before committing. Explicitly stage only project-related changes and inspect the staged file list and diff for unrelated data or secrets.
- Keep personal footage, generated outputs, virtual environments, API keys and sensitive files out of Git. Preserve the original recordings and keep reproducible benchmark metadata separate.
- Include README.md and video-analysis.md in the initial project documentation and maintain them as the project evolves.
- Push completed, verified changes to GitHub at the end of each approved implementation phase. Never force-push or rewrite history without explicit user approval.
- Report commits and push status in the completion summary. Stop at the approved scope and discuss major architectural changes before implementation.
