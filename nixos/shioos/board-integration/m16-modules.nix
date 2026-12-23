# Data-only intake for the independently checked public M16 closure.
{ host, moduleData }:
let
  input = builtins.path { path = moduleData; name = "ylp-m16-passive-modules"; };
  tools = builtins.path {
    path = ./.; name = "ylp-m16-module-data-tools";
    filter = path: type: type == "directory"
      || builtins.elem (builtins.baseNameOf path)
        [ "m16-passive.py" "m16-module-contract.json" "build-lock.json" ];
  };
in host.runCommandLocal "ylp-7.4.0-inactive-module-data" {
  nativeBuildInputs = [ host.python3 ];
} ''
  python3 -IB ${tools}/m16-passive.py --root ${input} \
    --published ${tools}/build-lock.json --candidate ${tools}/m16-module-contract.json
  mkdir "$out"
  cp -r ${input}/lib "$out/lib"
''
