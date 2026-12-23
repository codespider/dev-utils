import os

from invoke import task


@task
def py_lint(c):
    lint_config = os.getenv("LINT_CFG")
    if lint_config:
        c.run(f"poetry run flake8 --config {lint_config}")
        c.run(f"poetry run mypy --config-file {lint_config} scripts src")
    else:
        c.run("poetry run flake8")
        c.run("poetry run mypy")
@task
def test(c):
    c.run(f"poetry run pytest")
