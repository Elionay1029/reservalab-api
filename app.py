"""ReservaLab: uma API HTTP de exemplo que usa apenas a biblioteca padrão."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit


SCHEMA = """
CREATE TABLE IF NOT EXISTS equipamento (
  id INTEGER PRIMARY KEY,
  nome TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reserva (
  id INTEGER PRIMARY KEY,
  equipamento_id INTEGER NOT NULL REFERENCES equipamento(id),
  responsavel TEXT NOT NULL,
  inicio TEXT NOT NULL,
  fim TEXT NOT NULL,
  CHECK (inicio < fim)
);
CREATE INDEX IF NOT EXISTS idx_reserva ON reserva(equipamento_id, inicio, fim);
INSERT OR IGNORE INTO equipamento VALUES
  (1, 'Kit ESP32 de demonstração'),
  (2, 'Multímetro didático'),
  (3, 'Osciloscópio virtual');
"""


class ErroAPI(Exception):
    def __init__(self, status, mensagem):
        self.status = status
        super().__init__(mensagem)


def objeto_json_sem_duplicatas(pares):
    objeto = {}
    for chave, valor in pares:
        if chave in objeto:
            raise ErroAPI(400, "O corpo JSON não deve conter campos repetidos.")
        objeto[chave] = valor
    return objeto


def conectar(caminho):
    db = sqlite3.connect(caminho, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def normalizar_data(valor):
    if not isinstance(valor, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        valor,
    ):
        raise ErroAPI(400, "Use ISO 8601 com segundos e fuso, por exemplo 2030-01-10T14:00:00Z.")
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00")).astimezone(
            timezone.utc
        ).isoformat(timespec="seconds").replace("+00:00", "Z")
    except (ValueError, OverflowError):
        raise ErroAPI(400, "Data ou fuso inválido.") from None


def listar_disponiveis(db, consulta):
    """Consulta pontual de agenda; não bloqueia nem cria uma reserva."""
    mensagem = "Informe exatamente inicio e fim uma vez na consulta."
    try:
        parametros = parse_qs(consulta, keep_blank_values=True,
                              strict_parsing=True, max_num_fields=2,
                              errors="strict")
    except (ValueError, UnicodeError):
        raise ErroAPI(400, mensagem) from None
    if set(parametros) != {"inicio", "fim"} or any(
        len(valores) != 1 for valores in parametros.values()
    ):
        raise ErroAPI(400, mensagem)
    inicio = normalizar_data(parametros["inicio"][0])
    fim = normalizar_data(parametros["fim"][0])
    if inicio >= fim:
        raise ErroAPI(400, "O fim deve ser posterior ao início.")
    return db.execute(
        """SELECT id, nome FROM equipamento AS e
           WHERE NOT EXISTS (
               SELECT 1 FROM reserva AS r
               WHERE r.equipamento_id = e.id AND r.inicio < ? AND r.fim > ?
           )
           ORDER BY e.id""",
        (fim, inicio),
    )


def listar_reservas(db, consulta):
    ordem = " ORDER BY inicio, id"
    if not consulta:
        return db.execute("SELECT * FROM reserva" + ordem)
    mensagem = "Informe equipamento_id uma única vez, como inteiro positivo."
    try:
        parametros = parse_qs(consulta, keep_blank_values=True,
                              strict_parsing=True, max_num_fields=1,
                              errors="strict")
    except (ValueError, UnicodeError):
        raise ErroAPI(400, mensagem) from None
    if set(parametros) != {"equipamento_id"} or len(parametros["equipamento_id"]) != 1:
        raise ErroAPI(400, mensagem)
    valor = parametros["equipamento_id"][0]
    if not re.fullmatch(r"[0-9]{1,19}", valor) or not 1 <= int(valor) <= 2**63 - 1:
        raise ErroAPI(400, mensagem)
    return db.execute("SELECT * FROM reserva WHERE equipamento_id = ?" + ordem,
                      (int(valor),))


def criar_reserva(db, dados):
    campos = {"equipamento_id", "responsavel", "inicio", "fim"}
    if not isinstance(dados, dict) or set(dados) != campos:
        raise ErroAPI(400, "Informe exatamente equipamento_id, responsavel, inicio e fim.")
    equipamento_id = dados["equipamento_id"]
    responsavel = dados["responsavel"]
    if type(equipamento_id) is not int or not 1 <= equipamento_id <= 2**63 - 1:
        raise ErroAPI(400, "equipamento_id deve ser um inteiro positivo.")
    if not isinstance(responsavel, str) or not 1 <= len(responsavel.strip()) <= 80:
        raise ErroAPI(400, "responsavel deve ter de 1 a 80 caracteres.")
    if not responsavel.strip().isprintable():
        raise ErroAPI(400, "responsavel deve conter apenas caracteres imprimíveis.")
    inicio = normalizar_data(dados["inicio"])
    fim = normalizar_data(dados["fim"])
    if inicio >= fim:
        raise ErroAPI(400, "O fim deve ser posterior ao início.")

    # O bloqueio de escrita é obtido ANTES de consultar conflitos. Sem isso,
    # duas requisições poderiam ler a mesma agenda livre antes de inserir.
    db.execute("BEGIN IMMEDIATE")
    try:
        if db.execute("SELECT 1 FROM equipamento WHERE id = ?", (equipamento_id,)).fetchone() is None:
            raise ErroAPI(404, "Equipamento não encontrado.")
        conflito = db.execute(
            """SELECT 1 FROM reserva
               WHERE equipamento_id = ? AND inicio < ? AND fim > ?
               LIMIT 1""",
            (equipamento_id, fim, inicio),
        ).fetchone()
        if conflito:
            raise ErroAPI(409, "O equipamento já está reservado nesse intervalo.")
        cursor = db.execute(
            "INSERT INTO reserva (equipamento_id, responsavel, inicio, fim) VALUES (?, ?, ?, ?)",
            (equipamento_id, responsavel.strip(), inicio, fim),
        )
        resultado = dict(
            db.execute("SELECT * FROM reserva WHERE id = ?", (cursor.lastrowid,)).fetchone()
        )
        db.commit()
        return resultado
    except BaseException:
        db.rollback()
        raise


class Servidor(ThreadingHTTPServer):
    def __init__(self, endereco, caminho_banco):
        self.caminho_banco = caminho_banco
        with closing(conectar(caminho_banco)) as db:
            db.executescript(SCHEMA)
        super().__init__(endereco, Rotas)


class Rotas(BaseHTTPRequestHandler):
    def responder(self, status, payload, extra=None):
        corpo = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        for chave, valor in (extra or {}).items():
            self.send_header(chave, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def ler_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ErroAPI(415, "Envie Content-Type: application/json.")
        tamanho = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,10}", tamanho) or int(tamanho) == 0:
            raise ErroAPI(400, "Envie um corpo JSON com tamanho válido.")
        if int(tamanho) > 8192:
            raise ErroAPI(413, "Corpo JSON excede 8 KiB.")
        try:
            return json.loads(
                self.rfile.read(int(tamanho)).decode("utf-8"),
                object_pairs_hook=objeto_json_sem_duplicatas,
            )
        except (ValueError, RecursionError):
            raise ErroAPI(400, "Corpo JSON inválido.") from None

    def executar(self, metodo):
        try:
            url = urlsplit(self.path)
            caminho = url.path
            with closing(conectar(self.server.caminho_banco)) as db:
                if metodo == "GET":
                    if caminho == "/equipamentos":
                        registros = db.execute("SELECT * FROM equipamento ORDER BY id")
                    elif caminho == "/disponibilidade":
                        registros = listar_disponiveis(db, url.query)
                    elif caminho == "/reservas":
                        registros = listar_reservas(db, url.query)
                    elif re.fullmatch(r"/reservas/[0-9]{1,18}", caminho):
                        item = db.execute(
                            "SELECT * FROM reserva WHERE id = ?",
                            (int(caminho.rsplit("/", 1)[1]),),
                        ).fetchone()
                        if item is None:
                            raise ErroAPI(404, "Reserva não encontrada.")
                        self.responder(200, dict(item))
                        return
                    else:
                        raise ErroAPI(404, "Rota não encontrada.")
                    self.responder(200, [dict(item) for item in registros])
                elif caminho == "/reservas":
                    item = criar_reserva(db, self.ler_json())
                    self.responder(201, item, {"Location": f"/reservas/{item['id']}"})
                else:
                    raise ErroAPI(404, "Rota não encontrada.")
        except ErroAPI as erro:
            self.responder(erro.status, {"erro": str(erro)})
        except sqlite3.OperationalError as erro:
            if getattr(erro, "sqlite_errorname", "").startswith(("SQLITE_BUSY", "SQLITE_LOCKED")):
                self.responder(503, {"erro": "Banco ocupado; tente novamente."}, {"Retry-After": "1"})
            else:
                self.log_error("Erro de banco: %s", erro.__class__.__name__)
                self.responder(500, {"erro": "Não foi possível acessar o banco."})
        except TimeoutError:
            self.responder(408, {"erro": "Tempo limite ao receber o corpo."})

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def do_GET(self):
        self.executar("GET")

    def do_POST(self):
        self.executar("POST")


def main():
    parser = argparse.ArgumentParser(description="Inicia a API local ReservaLab.")
    parser.add_argument("--porta", type=int, default=8000)
    parser.add_argument("--banco", default="reservalab.db")
    args = parser.parse_args()
    with Servidor(("127.0.0.1", args.porta), args.banco) as servidor:
        print(f"ReservaLab em http://127.0.0.1:{servidor.server_port}", flush=True)
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
