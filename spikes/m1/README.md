# Milestone 1 spike

Throwaway code that tests the risky parts of the PRD. Delete it once milestones 5 and 6 are built. Don't import from it.

## Run the tests

```bash
./test.sh                  # everything, in parallel
./test.sh viewer viewer2   # only some groups
./test.sh down             # stop the containers
```

## Try the login browser on a phone

The phone must be on the same network as this computer. Only do this on a network you trust: the connection isn't encrypted.

```bash
docker compose run --rm -p 8020:8020 spike python viewer.py \
  --url http://testsite:8000/tricky/login --text "Your orders" --save-to state/tricky.json
```

Open the printed address on the phone, with this computer's network address in place of `THIS-COMPUTER`. Sign in with `demo` and `correct horse`; the region is Europe. For a real site, change `--url`, `--text` and `--save-to`.

Things to notice: does the keyboard open on the first tap, is the text easy to read, and does it still work after you switch to another app and back?

`state/`, `results/` and `sites.local.json` are ignored by Git. They hold live sessions and the names of real sites.
