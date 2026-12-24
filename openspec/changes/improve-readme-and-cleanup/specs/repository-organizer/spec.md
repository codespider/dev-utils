# Spec Delta

## MODIFIED Requirements

### Requirement: Repository hooks are preserved
`repo pull` SHALL NOT disable or override repository Git hooks; hooks that Git runs for a fast-forward merge SHALL run as with plain Git. The repository organizer guide (`docs/repo.md`) SHALL state that bulk updates can run repository hooks and should only be used on trusted repositories.

#### Scenario: Post-merge hook runs
- **GIVEN** an eligible repository with an executable `post-merge` hook that writes a marker file outside the repository
- **WHEN** the user runs `repo pull` and the repository is fast-forwarded
- **THEN** the marker file exists

#### Scenario: Hook warning is documented
- **WHEN** `docs/repo.md` is read
- **THEN** it states that `repo pull` can run repository hooks and should be used only on trusted repositories

### Requirement: Documented shell navigation
The repository organizer guide (`docs/repo.md`) SHALL document an opt-in `rcd` shell function for Bash and Zsh, between the markers `<!-- rcd:begin -->` and `<!-- rcd:end -->`. The function SHALL select a path from `repo ls` with fzf and change the caller's directory, quoting the path, leaving the directory unchanged on cancellation or empty input, and printing a clear message when fzf is missing. No file outside the installation SHALL be modified to install it.

#### Scenario: Documented function behaviour
- **GIVEN** the documented function sourced in Bash and in Zsh with a stub `fzf` on `PATH`
- **WHEN** the stub selects a repository path containing a space, then exits 130 (cancel), then `fzf` is removed from `PATH`
- **THEN** the shell changes into the selected path, then stays in that directory, then prints that fzf is required and returns non-zero

## ADDED Requirements

### Requirement: Single documented copy of the shell function
The `rcd` function SHALL appear in exactly one documentation file, so that the tested text is the text users copy.

#### Scenario: Single copy of the function
- **WHEN** `README.md` and `docs/*.md` are searched for `<!-- rcd:begin -->`
- **THEN** exactly one file, `docs/repo.md`, contains it, and the README links to that section instead of repeating the function
