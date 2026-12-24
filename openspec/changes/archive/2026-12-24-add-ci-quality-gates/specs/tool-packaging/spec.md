# Spec Delta

## MODIFIED Requirements

### Requirement: Descriptive package metadata
The distribution metadata SHALL include the summary "Command-line utilities for Git repository management, safe branch cleanup and JWT inspection and verification.", `README.md` as a Markdown long description, repository and issue-tracker URLs, keywords, and only classifiers that are accurate. The name `dev-utils` and version `0.1.0` SHALL be unchanged, and `Requires-Python` SHALL be `>=3.14`.

#### Scenario: Summary and long description
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains the summary above, `Description-Content-Type: text/markdown`, and a body that starts with the content of `README.md`

#### Scenario: Project URLs and keywords
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Project-URL` entries for the repository and the issue tracker, and a `Keywords` entry

#### Scenario: Accurate classifiers
- **WHEN** the built wheel's `Classifier` lines are inspected
- **THEN** they include `Programming Language :: Python :: 3 :: Only` and a `Programming Language :: Python :: 3.N` classifier for exactly the supported Python minor versions that have passed verification (3.14 and 3.15), name no other Python minor version (in particular not 3.13), and include no `License ::` or `Operating System ::` classifier

#### Scenario: Classifiers follow verification
- **GIVEN** a Python minor version that has not yet passed its verification (local for the 3.14 baseline, the hosted CI job for 3.15)
- **WHEN** the classifiers are inspected
- **THEN** no classifier names that version

#### Scenario: Identity unchanged
- **WHEN** the built wheel's `METADATA` is inspected
- **THEN** it contains `Name: dev-utils`, `Version: 0.1.0` and `Requires-Python: >=3.14`

#### Scenario: Unsupported interpreter rejected
- **WHEN** an installer resolves the distribution for Python 3.13
- **THEN** the distribution is not selected because of its `Requires-Python` constraint
