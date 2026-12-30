# Arquitetura e banco de dados

## Fluxo da API

```mermaid
flowchart LR
    C[Cliente HTTP local] -->|GET ou POST JSON| H[ThreadingHTTPServer / Rotas]
    H -->|GET: consultas| B[(SQLite)]
    H -->|POST: ler_json| V[Validar campos e horários UTC]
    V --> T[criar_reserva: BEGIN IMMEDIATE]
    T --> B
    B -->|conflito: rollback / 409| H
    B -->|inserção: commit / 201| H
    H -->|JSON e status HTTP| C
```

O servidor usa `http.server` da biblioteca padrão do Python e abre uma conexão SQLite por requisição. A transação de escrita consulta os intervalos antes de inserir. Uma reserva terminando às 15:00 e outra começando às 15:00 não conflitam (intervalos semiabertos).

## Modelo relacional

```mermaid
erDiagram
    EQUIPAMENTO ||--o{ RESERVA : "tem"
    EQUIPAMENTO {
        INTEGER id PK
        TEXT nome
    }
    RESERVA {
        INTEGER id PK
        INTEGER equipamento_id FK
        TEXT responsavel
        TEXT inicio
        TEXT fim
    }
```

- `equipamento_id` referencia `equipamento.id`; as chaves estrangeiras são ativadas em cada conexão.
- SQLite impõe `CHECK (inicio < fim)`. As datas são convertidas para UTC antes de persistir.
- O índice `idx_reserva(equipamento_id, inicio, fim)` auxilia consultas de sobreposição.
- A lógica de sobreposição está na aplicação, protegida por `BEGIN IMMEDIATE`; não é uma restrição independente do banco.
- O banco é criado com três equipamentos fictícios. Não há tabelas de usuários nem autenticação: o projeto é uma demonstração local.

Veja [app.py](../app.py) e o [contrato OpenAPI](openapi.json).
