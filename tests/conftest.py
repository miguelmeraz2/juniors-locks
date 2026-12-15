"""v0.21.3 pytest glue so `python -m pytest tests` runs every suite.

The suites were written as scripts (python tests/test_x.py). These fixtures let pytest
call the NBA player-forecast checks directly; tests/test_suites.py runs the others."""
import pytest


@pytest.fixture(scope='module')
def data():
    import test_nba_player_forecast as T
    return T.synthetic()


@pytest.fixture(scope='module')
def result(data):
    import test_nba_player_forecast as T
    r = T.M.build(data, gbm=False)
    T.M.check(r)
    return r


@pytest.fixture
def tmp(tmp_path):
    return tmp_path
