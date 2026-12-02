# Build main.pdf with pdflatex + bibtex (latexmk needs perl, which this machine lacks).
# Usage: .\build.ps1   -> prints page count, undefined references and overfull boxes.
Set-Location $PSScriptRoot
pdflatex -interaction=nonstopmode -halt-on-error main.tex > $null
bibtex main > $null
pdflatex -interaction=nonstopmode -halt-on-error main.tex > $null
pdflatex -interaction=nonstopmode -halt-on-error main.tex > $null
$log = Get-Content main.log -Raw -Encoding Default
if ($log -match 'Output written on main.pdf \((\d+) page') { "pages: $($Matches[1])" } else { "BUILD FAILED"; ($log -split "`n" | Select-String '^!' -Context 0,3 | Select-Object -First 5) }
"undefined refs/cites: " + ([regex]::Matches($log, 'undefined').Count)
"overfull boxes: " + ([regex]::Matches($log, 'Overfull \\hbox').Count)
