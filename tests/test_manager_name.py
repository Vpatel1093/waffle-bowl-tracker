from types import SimpleNamespace as NS

from app.services.yahoo_service import manager_name


def test_reads_first_of_managers_list():
    # yfpy leaves team.manager empty and fills team.managers
    team = NS(manager=NS(nickname=None), managers=[NS(nickname=b"Kim")])
    assert manager_name(team) == "Kim"


def test_unknown_when_no_managers():
    assert manager_name(NS(manager=None, managers=[])) == "Unknown"
