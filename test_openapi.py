"""Verifica se os exemplos documentados correspondem às respostas HTTP reais."""
import json
from pathlib import Path
import unittest
from urllib.parse import urlencode

from test_api import req, servidor
from tempfile import TemporaryDirectory


class TestContratoOpenAPI(unittest.TestCase):
    def test_exemplos_documentados(self):
        spec = json.loads((Path(__file__).parent / "docs/openapi.json").read_text(encoding="utf-8"))
        paths = spec["paths"]
        self.assertEqual(set(paths), {"/equipamentos", "/reservas", "/reservas/{id}", "/disponibilidade"})
        self.assertEqual(spec["openapi"], "3.0.3")
        with TemporaryDirectory() as pasta, servidor(Path(pasta) / "contrato.db") as porta:
            def exemplo(rota, metodo, codigo):
                return paths[rota][metodo]["responses"][str(codigo)]["content"]["application/json"]["example"]

            self.assertEqual(req(porta, "GET", "/equipamentos")[:2],
                             (200, exemplo("/equipamentos", "get", 200)))
            payload = paths["/reservas"]["post"]["requestBody"]["content"]["application/json"]["example"]
            status, reserva, location = req(porta, "POST", "/reservas", payload)
            self.assertEqual((status, reserva), (201, exemplo("/reservas", "post", 201)))
            self.assertEqual(location, "/reservas/1")
            self.assertEqual(req(porta, "GET", location)[:2],
                             (200, exemplo("/reservas/{id}", "get", 200)))
            self.assertEqual(req(porta, "GET", "/reservas")[:2],
                             (200, exemplo("/reservas", "get", 200)))
            filtro = urlencode({p["name"]: p["example"] for p in paths["/reservas"]["get"]["parameters"]})
            self.assertEqual(req(porta, "GET", "/reservas?" + filtro)[:2],
                             (200, exemplo("/reservas", "get", 200)))
            self.assertEqual(req(porta, "GET", "/reservas?equipamento_id=0")[:2],
                             (400, exemplo("/reservas", "get", 400)))
            consulta = urlencode({p["name"]: p["example"] for p in paths["/disponibilidade"]["get"]["parameters"]})
            self.assertEqual(req(porta, "GET", "/disponibilidade?" + consulta)[:2],
                             (200, exemplo("/disponibilidade", "get", 200)))
            self.assertEqual(req(porta, "POST", "/reservas", payload)[:2],
                             (409, exemplo("/reservas", "post", 409)))
            self.assertEqual(req(porta, "GET", "/reservas/99")[:2],
                             (404, exemplo("/reservas/{id}", "get", 404)))
