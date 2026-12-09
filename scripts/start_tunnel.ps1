param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
npx --yes tunnelmole $Port
