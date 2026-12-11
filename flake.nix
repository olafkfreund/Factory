{
  description = "Factory program hub — dev shell for tooling (YAML/JSON validation, GitHub CLI, Python linting)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # The Factory hub is the spec/contract + docs home; this shell carries the
      # lightweight tooling the helper scripts and maintenance tasks need, so
      # nothing has to be installed system-wide. Add packages here as needed.
      forAllSystems = nixpkgs.lib.genAttrs [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
        "x86_64-darwin"
      ];

      mkFactoryCli =
        pkgs:
        pkgs.python3Packages.buildPythonApplication {
          pname = "factory-cli";
          version = "0.1.0";
          pyproject = true;
          src = ./shared/factory-cli;
          build-system = [ pkgs.python3Packages.setuptools ];
          dependencies = with pkgs.python3Packages; [
            pyyaml
            mcp
          ];
          doCheck = false;
          meta.mainProgram = "factory";
        };
    in
    {
      packages = forAllSystems (
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          factoryCli = mkFactoryCli pkgs;
        in
        {
          factory-cli = factoryCli;
          default = factoryCli;
        }
      );

      apps = forAllSystems (system: {
        factory = {
          type = "app";
          program = "${self.packages.${system}.factory-cli}/bin/factory";
        };
        default = self.apps.${system}.factory;
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          # The packages the CI hub-test and ruff + mypy ratchet jobs install
          # (contracts.yml, code-quality.yml; Factory#3965). CI runs Python
          # 3.11, but this nixpkgs cannot evaluate httpx for 3.11 (sphinx 9.1
          # refuses it), so 3.12, the nearest that does.
          pythonEnv = pkgs.python312.withPackages (
            ps: with ps; [
              pyyaml
              requests
              mcp
              pytest
              pytest-asyncio
              pydantic
              jsonschema
              httpx
              mypy
              types-pyyaml
            ]
          );
        in
        {
          default = pkgs.mkShell {
            packages = [
              pythonEnv
              pkgs.jq # JSON wrangling
              pkgs.yq-go # YAML on the CLI
              pkgs.ruff # Python lint/format (matches the repos' gate)
              pkgs.gh # GitHub CLI
              pkgs.git
              pkgs.curl
              pkgs.nodejs_22 # npx jscpd@4 (CI pins Node 20, which nixpkgs marks insecure)
              pkgs.gitleaks # pre-commit hook
              pkgs.pre-commit
            ];
          };
        }
      );
    };
}
