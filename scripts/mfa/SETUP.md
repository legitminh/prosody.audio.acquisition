# installations
## install mfa

https://montreal-forced-aligner.readthedocs.io/en/installation-docs-update/installation.html

## praatio
`uv add praatio`

# running
## running mfa via conda
for example, getting version:
`conda run -n aligner mfa version`

## try mfa out immediately
```
g -n -B 3 -A 1 \
  'text = "(some|people)"' \
  /tmp/mfa_demo/aligned/sample.TextGrid
```
