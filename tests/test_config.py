"""Checks on the project's settings files. Run them with:  pytest"""

import tomllib


def test_vercel_and_github_install_the_same_libraries():
    # Vercel reads the library list from pyproject.toml, GitHub Actions from
    # requirements.txt. If they drift apart, one of them would break.
    with open("pyproject.toml", "rb") as file:
        pyproject = tomllib.load(file)
    with open("requirements.txt") as file:
        requirements = [line.strip() for line in file if line.strip()]

    assert sorted(pyproject["project"]["dependencies"]) == sorted(requirements)
