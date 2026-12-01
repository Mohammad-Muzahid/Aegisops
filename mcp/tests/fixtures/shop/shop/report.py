import subprocess


class Report:
    def build(self, name):
        return self.render(name)

    def render(self, name):
        return subprocess.run(f"echo {name}", shell=True, check=False)  # noqa: S602  (deliberate: Semgrep test fixture)
