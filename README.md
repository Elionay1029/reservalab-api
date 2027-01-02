# ReservaLab API

**Uma agenda de equipamentos compartilhados que impede reservas duplicadas.** Projeto pessoal de portfólio: API REST, SQL e testes de concorrência com um laboratório fictício.

## Rodar localmente

Requisito: **Python 3.11 ou superior**. Não precisa instalar pacotes.

```bash
python app.py
```

O banco SQLite é criado com três equipamentos de exemplo. A API escuta apenas em `127.0.0.1:8000`. Para escolher outra porta ou arquivo, use `python app.py --porta 8080 --banco outra-agenda.db`.

## Demo em três comandos

Execute a partir da raiz do projeto. No PowerShell, use `curl.exe` caso `curl` seja um alias.

```bash
curl http://127.0.0.1:8000/equipamentos
curl -i -H "Content-Type: application/json" -d "@exemplo.json" http://127.0.0.1:8000/reservas
curl http://127.0.0.1:8000/reservas
```

A primeira reserva retorna **201** e fornece a URL individual no cabeçalho `Location`. Repita o POST para ver o **409**. A API recebe datas com fuso, como o exemplo com horário de Manaus, e devolve em UTC.

| Método | Caminho | Resultado |
| --- | --- | --- |
| GET | `/equipamentos` | Lista os equipamentos cadastrados |
| GET | `/disponibilidade?inicio=…&fim=…` | Lista somente equipamentos livres no intervalo |
| GET | `/reservas` | Lista as reservas por horário inicial; aceita `?equipamento_id=1` |
| GET | `/reservas/{id}` | Exibe uma reserva ou retorna 404 |
| POST | `/reservas` | Cria reserva ou responde com o erro em JSON |

Na criação, informe `equipamento_id` (inteiro positivo), `responsavel` (texto de até 80 caracteres), `inicio` e `fim` (ISO 8601 com segundos e fuso; os minutos do deslocamento devem estar entre 00 e 59). Cada campo deve aparecer uma única vez no JSON; campos repetidos retornam 400 sem criar reserva. Erros retornam `{"erro": "mensagem"}`. Status principais: **400** entrada inválida, **404** equipamento inexistente, **409** conflito e **415** corpo sem o tipo de mídia JSON.

## Consultar reservas de um equipamento

```bash
curl "http://127.0.0.1:8000/reservas?equipamento_id=1"
```

O filtro opcional retorna só as reservas daquele equipamento, ordenadas por início e ID. Sem o filtro, a lista continua completa. Um identificador positivo sem reservas retorna `[]` (200); filtros vazios, repetidos, desconhecidos ou fora do intervalo de inteiros de 64 bits retornam 400.

## Consultar disponibilidade antes de reservar

```bash
curl -G --data-urlencode "inicio=2030-04-10T10:00:00-04:00" --data-urlencode "fim=2030-04-10T11:00:00-04:00" http://127.0.0.1:8000/disponibilidade
```

A rota retorna uma lista ordenada por ID de equipamentos livres, sem nomes de responsáveis. Os horários seguem as mesmas regras de fuso e intervalos consecutivos da criação. Se todos estiverem ocupados, retorna `[]` (200). Os dois parâmetros são obrigatórios e únicos; parâmetros extras e intervalos inválidos retornam 400. Essa consulta não bloqueia a agenda: o POST ainda pode retornar 409 se alguém reservar antes.

## Documentação da API e arquitetura

- [Contrato OpenAPI 3.0 (JSON)](docs/openapi.json): endpoints, esquemas, exemplos de sucesso e erros HTTP. Importe o arquivo em um visualizador compatível com OpenAPI/Swagger para explorar o contrato.
- [Arquitetura e modelo de dados](docs/architecture.md): fluxo HTTP, atomicidade e relacionamento entre equipamentos e reservas.

A API local não disponibiliza uma interface Swagger UI nem cabeçalhos CORS. Para executar os exemplos, inicie o servidor e use os comandos acima; o arquivo OpenAPI pode ser usado para consulta mesmo com a API desligada.

## Como evita a corrida entre duas requisições?

O intervalo é **[início, fim)**: uma nova reserva pode começar exatamente quando a anterior termina. A regra SQL detecta conflito se `inicio_existente < fim_novo` **e** `fim_existente > inicio_novo`, para o mesmo equipamento. Uma transação `BEGIN IMMEDIATE` garante que a checagem e a inserção ocorram na mesma janela exclusiva de escrita. Assim, a segunda requisição concorrente só verifica a agenda depois que a primeira termina sua transação.

## Testes

```bash
python -m unittest -v
```

A suíte sobe o servidor de verdade em portas livres e usa um banco descartável por teste. Exercita o contrato HTTP, a normalização de fuso, intervalos consecutivos, erros de entrada, concorrência e persistência. Um teste adicional verifica os exemplos de OpenAPI contra a API em execução. O workflow do GitHub Actions executa a suíte em pull requests e pushes para a branch principal, com Python 3.11 e 3.12.

## Escopo

É uma demonstração local, não um serviço pronto para produção. Não possui autenticação, gestão de usuários, alteração ou cancelamento de reservas. Use somente dados fictícios.
