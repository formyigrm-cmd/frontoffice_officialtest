Rebuild the dev save, run tests, take screenshots:
  python3 -m ingest.import_league GM-Lab-league-full-day177.md saves/dev
  python3 -m unittest tests.test_phase0
  PYTHONPATH=. python3 tools/shoot.py shots
Run: GMGAME_SAVE=saves/dev flask --app app run
