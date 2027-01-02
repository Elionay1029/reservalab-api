"""Testes de integração: executam o servidor e acessam as rotas de verdade."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from urllib.parse import urlencode


@contextmanager
def servidor(banco):
    with subprocess.Popen(
        [sys.executable, "app.py", "--banco", str(banco), "--porta", "0"],
        cwd=Path(__file__).parent.resolve(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    ) as proc:
        try:
            porta = int(proc.stdout.readline().strip().rsplit(":", 1)[1])
            yield porta
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def req(porta, metodo, rota, dados=None, *, corpo=None, mime="application/json"):
    conn = HTTPConnection("127.0.0.1", porta, timeout=10)
    try:
        if dados is not None:
            corpo = json.dumps(dados)
        conn.request(metodo, rota, body=corpo, headers={"Content-Type": mime} if corpo else {})
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read()), resp.getheader("Location")
    finally:
        conn.close()


BASE = {
    "equipamento_id": 1,
    "responsavel": "Pessoa de teste",
    "inicio": "2030-04-10T10:00:00-04:00",
    "fim": "2030-04-10T11:00:00-04:00",
}


class TestReservaLab(unittest.TestCase):
    def setUp(self):
        pasta = self.enterContext(TemporaryDirectory())
        self.banco = Path(pasta) / "teste.db"
        self.porta = self.enterContext(servidor(self.banco))

    def test_lista_equipamentos_ficticios(self):
        status, dados, _ = req(self.porta, "GET", "/equipamentos")
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in dados], [1, 2, 3])

    def test_cria_e_consulta_reserva_por_link(self):
        status, dados, link = req(self.porta, "POST", "/reservas", BASE)
        self.assertEqual(status, 201)
        self.assertEqual(dados["inicio"], "2030-04-10T14:00:00Z")
        self.assertEqual(req(self.porta, "GET", link)[:2], (200, dados))

    def test_rejeita_sobreposicao_em_fusos_diferentes(self):
        self.assertEqual(req(self.porta, "POST", "/reservas", BASE)[0], 201)
        sobreposta = dict(BASE, inicio="2030-04-10T14:30:00Z", fim="2030-04-10T15:30:00Z")
        self.assertEqual(req(self.porta, "POST", "/reservas", sobreposta)[0], 409)

    def test_aceita_intervalo_contiguo_e_outro_equipamento(self):
        self.assertEqual(req(self.porta, "POST", "/reservas", BASE)[0], 201)
        contigua = dict(BASE, inicio="2030-04-10T15:00:00Z", fim="2030-04-10T16:00:00Z")
        self.assertEqual(req(self.porta, "POST", "/reservas", contigua)[0], 201)
        self.assertEqual(req(self.porta, "POST", "/reservas", dict(BASE, equipamento_id=2))[0], 201)

    def test_valida_campos_tipo_e_equipamento(self):
        for payload in (
            dict(BASE, inicio="2030-04-10T10:00:00"),
            dict(BASE, fim=BASE["inicio"]),
            dict(BASE, equipamento_id=True),
            dict(BASE, responsavel="   "),
            dict(BASE, campo_inesperado=42),
        ):
            with self.subTest(payload=payload):
                self.assertEqual(req(self.porta, "POST", "/reservas", payload)[0], 400)
        self.assertEqual(req(self.porta, "POST", "/reservas", dict(BASE, equipamento_id=42))[0], 404)
        self.assertEqual(req(self.porta, "POST", "/reservas", corpo="{")[0], 400)
        self.assertEqual(req(self.porta, "POST", "/reservas", corpo="{}", mime="text/plain")[0], 415)
        self.assertEqual(req(self.porta, "POST", "/reservas", corpo="x" * 9000)[0], 413)

    def test_rejeita_campos_json_repetidos_sem_salvar(self):
        valido = json.dumps(BASE)
        for extra in ('"equipamento_id": 2', '"equipamento_id": 1',
                      '"responsavel": "Outra pessoa de teste"',
                      r'"equipamento_\u0069d": 2'):
            with self.subTest(extra=extra):
                corpo = valido[:-1] + ", " + extra + "}"
                status, resposta, _ = req(self.porta, "POST", "/reservas", corpo=corpo)
                self.assertEqual(status, 400)
                self.assertEqual(resposta, {"erro": "O corpo JSON não deve conter campos repetidos."})
        self.assertEqual(req(self.porta, "GET", "/reservas")[1], [])
        self.assertEqual(req(self.porta, "POST", "/reservas", BASE)[0], 201)

    def test_rejeita_minutos_invalidos_no_fuso(self):
        for fuso in ("+00:60", "-00:60", "+01:99", "+24:00", "-24:00"):
            with self.subTest(fuso=fuso):
                payload = dict(BASE, inicio="2030-04-10T10:00:00" + fuso)
                self.assertEqual(req(self.porta, "POST", "/reservas", payload)[0], 400)
        self.assertEqual(req(self.porta, "GET", "/reservas")[1], [])

    def test_aceita_fuso_valido_com_minutos(self):
        payload = dict(BASE, inicio="2030-04-10T10:00:00+05:45",
                       fim="2030-04-10T11:00:00+05:45")
        status, dados, _ = req(self.porta, "POST", "/reservas", payload)
        self.assertEqual(status, 201)
        self.assertEqual(dados["inicio"], "2030-04-10T04:15:00Z")
        self.assertEqual(dados["fim"], "2030-04-10T05:15:00Z")

    def test_apenas_uma_reserva_concorrente(self):
        barreira = Barrier(2, timeout=5)

        def tentar():
            barreira.wait()
            return req(self.porta, "POST", "/reservas", BASE)[0]

        with ThreadPoolExecutor(2) as executor:
            futures = [executor.submit(tentar) for _ in range(2)]
            self.assertEqual(sorted(f.result() for f in futures), [201, 409])
        self.assertEqual(len(req(self.porta, "GET", "/reservas")[1]), 1)

    def test_disponibilidade_consulta_intervalo_sem_gravar(self):
        def livres(inicio, fim):
            rota = "/disponibilidade?" + urlencode({"inicio": inicio, "fim": fim})
            status, dados, _ = req(self.porta, "GET", rota)
            self.assertEqual(status, 200)
            self.assertTrue(all(set(item) == {"id", "nome"} for item in dados))
            return [item["id"] for item in dados]

        inicio, fim = "2030-04-10T14:00:00Z", "2030-04-10T15:00:00Z"
        self.assertEqual(livres(inicio, fim), [1, 2, 3])
        self.assertEqual(req(self.porta, "POST", "/reservas", BASE)[0], 201)
        self.assertEqual(livres(inicio, fim), [2, 3])
        self.assertEqual(livres("2030-04-10T19:45:00+05:45",
                                "2030-04-10T20:45:00+05:45"), [2, 3])
        self.assertEqual(livres(fim, "2030-04-10T16:00:00Z"), [1, 2, 3])
        self.assertEqual(livres("2030-04-10T13:00:00Z", inicio), [1, 2, 3])
        for equipamento in (2, 3):
            self.assertEqual(req(self.porta, "POST", "/reservas",
                                 dict(BASE, equipamento_id=equipamento))[0], 201)
        self.assertEqual(livres(inicio, fim), [])
        self.assertEqual(len(req(self.porta, "GET", "/reservas")[1]), 3)

    def test_disponibilidade_rejeita_consulta_invalida(self):
        inicio, fim = "2030-04-10T14:00:00Z", "2030-04-10T15:00:00Z"
        for consulta in (
            "", "inicio=" + inicio, "inicio=" + inicio + "&fim=",
            urlencode({"inicio": inicio, "fim": inicio}),
            urlencode({"inicio": fim, "fim": inicio}),
            urlencode({"inicio": inicio, "fim": fim, "outro": "1"}),
            urlencode([("inicio", inicio), ("inicio", inicio), ("fim", fim)]),
            urlencode({"inicio": "2030-04-10T10:00:00+00:60", "fim": fim}),
            "inicio=%FF&fim=" + fim,
        ):
            with self.subTest(consulta=consulta):
                self.assertEqual(req(self.porta, "GET", "/disponibilidade?" + consulta)[0], 400)
        self.assertEqual(req(self.porta, "GET", "/reservas")[1], [])

    def test_lista_reservas_por_equipamento(self):
        for equipamento in (2, 1):
            self.assertEqual(req(self.porta, "POST", "/reservas",
                                 dict(BASE, equipamento_id=equipamento))[0], 201)
        status, dados, _ = req(self.porta, "GET", "/reservas?equipamento_id=1")
        self.assertEqual(status, 200)
        self.assertEqual([item["equipamento_id"] for item in dados], [1])
        self.assertEqual(req(self.porta, "GET", "/reservas?equipamento_id=3")[:2], (200, []))
        self.assertEqual(req(self.porta, "GET", "/reservas?equipamento_id=99")[:2], (200, []))
        self.assertEqual(len(req(self.porta, "GET", "/reservas")[1]), 2)

    def test_lista_reservas_rejeita_filtro_invalido(self):
        for consulta in ("equipamento_id=", "equipamento_id=0", "equipamento_id=-1",
                         "equipamento_id=1.5", "equipamento_id=9223372036854775808",
                         "equipamento_id=1&equipamento_id=2", "outro=1",
                         "equipamento_id=%FF", "equipamento_id=1&outro=2"):
            with self.subTest(consulta=consulta):
                self.assertEqual(req(self.porta, "GET", "/reservas?" + consulta)[0], 400)
        self.assertEqual(req(self.porta, "GET", "/reservas")[:2], (200, []))

    def test_persistencia_entre_instancias(self):
        self.assertEqual(req(self.porta, "POST", "/reservas", BASE)[0], 201)
        with servidor(self.banco) as outra_porta:
            status, dados, _ = req(outra_porta, "GET", "/reservas")
        self.assertEqual(status, 200)
        self.assertEqual(dados[0]["responsavel"], BASE["responsavel"])


if __name__ == "__main__":
    unittest.main()
