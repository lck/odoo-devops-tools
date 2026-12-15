"""Completion generation and real shell checks."""

from __future__ import annotations

import os
import shutil
import unittest

from tests.common import WorkspaceTest, cli, ok, run


class GeneratedCompletions(WorkspaceTest):
    def test_all_four_shells_generate(self):
        for shell in ("bash", "zsh", "fish", "powershell"):
            with self.subTest(shell=shell):
                script = ok(cli("completion", shell))
                self.assertIn("docker", script)
                self.assertIn("venv", script)
                self.assertIn("setup", script)
                self.assertIn("init", script)
                self.assertIn("set-system-parameters", script)
                self.assertIn("psql", script)
                self.assertIn("inspect", script)
                self.assertIn("install-tools", script)
                self.assertIn("sync-force", script)
                if shell == "fish":
                    self.assertIn("action init' -l set -r -f", script)
                    self.assertIn("action init' -l extra-var -r -f", script)
                else:
                    self.assertIn("--set", script)
                    self.assertIn("--extra-var", script)
                self.assertIn("-r", script)
                self.assertNotIn("odoo-version", script)
                self.assertNotIn("--name", script)

    @unittest.skipIf(os.name == "nt", "Bash execution is tested on Linux; Windows uses PowerShell")
    def test_bash_completion_executes(self):
        if not shutil.which("bash"):
            self.skipTest("bash unavailable")
        path = self.root / "completion.bash"
        path.write_text(ok(cli("completion", "bash")), encoding="utf-8")
        bash = r'''
          set -e
          source "$1"
          COMP_WORDS=(odoo-compose do); COMP_CWORD=1; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' docker '* ]]
          COMP_WORDS=(odoo-compose se); COMP_CWORD=1; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " != *' setup '* ]]
          COMP_WORDS=(odoo-compose venv in); COMP_CWORD=2; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' init '* ]]
          COMP_WORDS=(odoo-compose venv ''); COMP_CWORD=2; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' start '* && " ${COMPREPLY[*]} " == *' stop '* ]]
          [[ " ${COMPREPLY[*]} " != *' up '* && " ${COMPREPLY[*]} " != *' down '* ]]
          COMP_WORDS=(odoo-compose docker ''); COMP_CWORD=2; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' up '* && " ${COMPREPLY[*]} " == *' down '* && " ${COMPREPLY[*]} " == *' start '* ]]
          COMP_WORDS=(odoo-compose venv start --wait); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --wait-timeout '* ]]
          COMP_WORDS=(odoo-compose docker init --od); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " != *' --odoo-version '* ]]
          COMP_WORDS=(odoo-compose docker init --se); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --set '* ]]
          COMP_WORDS=(odoo-compose venv init --ex); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --extra-var '* ]]
          COMP_WORDS=(odoo-compose docker init --na); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " != *' --name '* ]]
          COMP_WORDS=(odoo-compose docker setup --cre); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --create-docker-deploy '* ]]
          COMP_WORDS=(odoo-compose docker setup --sync-force ad); COMP_CWORD=4; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' addons '* ]]
          COMP_WORDS=(odoo-compose venv setup --sync --sy); COMP_CWORD=4; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --sync-force '* ]]
          COMP_WORDS=(odoo-compose docker setup --pu); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --pull '* ]]
          COMP_WORDS=(odoo-compose venv setup --pu); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " != *' --pull '* ]]
          COMP_WORDS=(odoo-compose docker setup --bu); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --build '* ]]
          [[ " ${COMPREPLY[*]} " != *' --build-bundle '* ]]
          COMP_WORDS=(odoo-compose venv setup --bu); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --build '* ]]
          [[ " ${COMPREPLY[*]} " == *' --build-bundle '* ]]
          COMP_WORDS=(odoo-compose venv setup --inst); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --install-tools '* ]]
          COMP_WORDS=(odoo-compose docker setup --inst); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " != *' --install-tools '* ]]
          COMP_WORDS=(odoo-compose venv run -r); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' -r '* ]]
          COMP_WORDS=(odoo-compose docker start work); COMP_CWORD=3; _odoo_compose_completion
          [[ ${#COMPREPLY[@]} -eq 0 ]]
          COMP_WORDS=(odoo-compose venv stop work); COMP_CWORD=3; _odoo_compose_completion
          [[ ${#COMPREPLY[@]} -eq 0 ]]
          COMP_WORDS=(odoo-compose venv inspect work); COMP_CWORD=3; _odoo_compose_completion
          [[ ${#COMPREPLY[@]} -eq 0 ]]
          COMP_WORDS=(odoo-compose venv inspect --ro); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' --root '* ]]
          COMP_WORDS=(odoo-compose docker start --root work); COMP_CWORD=4; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' workspace '* ]]
          COMP_WORDS=(odoo-compose venv setup work); COMP_CWORD=3; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' workspace '* ]]
          COMP_WORDS=(odoo-compose completion po); COMP_CWORD=2; _odoo_compose_completion
          [[ " ${COMPREPLY[*]} " == *' powershell '* ]]
        '''
        ok(run("bash", "-c", bash, "bash", path, cwd=self.root))

    def test_zsh_and_fish_real_shells(self):
        for shell in ("zsh", "fish"):
            if not shutil.which(shell):
                continue  # Installed in Linux CI; optional on developer machines.
            script = self.root / f"completion.{shell}"
            script.write_text(ok(cli("completion", shell)))
            ok(run(shell, "-n", script))
            if shell == "fish":
                text = ok(run("fish", "-c", f"source '{script}'; complete -C 'odoo-compose do'"))
                self.assertIn("docker", text)
                text = ok(run("fish", "-c", f"source '{script}'; complete -C 'odoo-compose venv setup --bu'"))
                self.assertIn("--build", text)
                self.assertIn("--build-bundle", text)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_powershell_completion(self):
        # Python owns process exits; PowerShell only exercises tab completion.
        script = self.root / "completion.ps1"
        script.write_text(ok(cli("completion", "powershell")), encoding="utf-8")
        code = r'''
          . $args[0]
          $cases = @(
            @('odoo-compose do', 'docker'),
            @('odoo-compose venv se', 'setup'),
            @('odoo-compose venv setup --bu', '--build-bundle'),
            @('odoo-compose docker setup --bu', '--build'),
            @('odoo-compose docker setup --cre', '--create-docker-deploy')
          )
          foreach ($case in $cases) {
            $items = [System.Management.Automation.CommandCompletion]::CompleteInput($case[0], $case[0].Length, $null)
            $values = @($items.CompletionMatches | ForEach-Object CompletionText)
            if ($values -notcontains $case[1]) { throw "Missing '$($case[1])' from $($case[0]): $values" }
          }
        '''
        codefile = self.root / "assert-completion.ps1"
        codefile.write_text(code, encoding="utf-8")
        ok(run("pwsh", "-NoProfile", "-File", codefile, script))
