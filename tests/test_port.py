"""The server's port when Windows refuses an ephemeral one (WinError 10013)."""

import socket

from sijil import __main__ as shell


def refuse(ports):
    real = socket.socket.bind

    def bind(self, address):
        if ports == "all" or address[1] in ports:
            raise PermissionError(10013, "An attempt was made to access a socket in a way "
                                         "forbidden by its access permissions")
        return real(self, address)
    return bind


def test_windows_pick_first():
    assert shell.free_port() > 0


def test_ephemeral_refused_falls_back(monkeypatch):
    monkeypatch.setattr(socket.socket, "bind", refuse({0}))
    port = shell.free_port()
    assert port is not None and 20000 <= port < 48000


def test_every_port_refused(monkeypatch):
    monkeypatch.setattr(socket.socket, "bind", refuse("all"))
    assert shell.free_port() is None


def test_no_port_stops_with_a_reason(sandbox, monkeypatch, capsys):
    monkeypatch.setattr(shell, "free_port", lambda: None)
    assert shell.main(["--no-window"]) == 1
    assert "Windows refused it a network port" in capsys.readouterr().err
