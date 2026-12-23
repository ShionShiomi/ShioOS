{ config, lib, pkgs, ... }:
let
  cfg = config.programs.shioObserver;
  validActionUid = builtins.isInt cfg.actionUid && cfg.actionUid > 0 && cfg.actionUid < 4294967295;
  actionsReady = cfg.actionsEnable && cfg.enable && validActionUid && cfg.actionPackage != null;
in
{
  options.programs.shioObserver = {
    enable = lib.mkEnableOption "ShioOS read-only local stdio MCP for stage 2";
    ylpReadiness = lib.mkEnableOption "one-scope passive YLP-W00 hardware evidence";
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.callPackage ./package.nix { withYlpReadiness = cfg.ylpReadiness; };
      description = "The unprivileged shioctl CLI and MCP server.";
    };
    actionsEnable = lib.mkEnableOption "the separate opt-in ShioOS user actions MCP";
    actionUid = lib.mkOption {
      type = lib.types.nullOr lib.types.int;
      default = null;
      description = "Fixed local non-root owner UID for bounded user actions.";
    };
    actionPackage = lib.mkOption {
      type = lib.types.nullOr lib.types.package;
      default = null;
      description = "The separate fixed-owner user actions MCP package.";
    };
  };
  config = lib.mkMerge [
    {
      assertions = [ {
        assertion = !cfg.ylpReadiness || cfg.enable;
        message = "ShioOS YLP readiness requires the local Shio MCP module.";
      } {
        assertion = !cfg.actionsEnable || (cfg.enable && validActionUid && cfg.actionPackage != null);
        message = "ShioOS user actions require read-only MCP, a positive owner UID and an action package.";
      } ];
    }
    (lib.mkIf cfg.enable {
      environment.systemPackages = [ cfg.package ];
      environment.etc."shio/mcp.json".text = builtins.toJSON {
        mcpServers.shio = {
          command = if actionsReady then "${cfg.actionPackage}/bin/shioctl-actions" else "${cfg.package}/bin/shioctl";
          args = [ "mcp" ];
        };
      };
    })
    (lib.mkIf actionsReady {
      environment.systemPackages = [ cfg.actionPackage ];
      # Declared only; deliberately no installation target or automatic start.
      systemd.user.services.shio-notes-index = {
        description = "ShioOS local notes index (opt-in owner only)";
        unitConfig.ConditionUser = toString cfg.actionUid;
        serviceConfig = {
          Type = "simple";
          ExecStart = "${cfg.actionPackage}/bin/shioctl-actions worker-user";
          NoNewPrivileges = true;
          UMask = "0077";
        };
      };
    })
  ];
}
