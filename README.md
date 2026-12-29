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
| GET | `/reservas` | Lista as reservas por horário inicial |
| GET | `/reservas/{id}` | Exibe uma reserva ou retorna 404 |
| POST | `/reservas` | Cria reserva ou responde com o erro em JSON |

Na criação, informe `equipamento_id` (inteiro positivo), `responsavel` (texto de até 80 caracteres), `inicio` e `fim` (ISO 8601 com segundos e fuso; os minutos do deslocamento devem estar entre 00 e 59). Erros retornam `{"erro": "mensagem"}`. Status principais: **400** entrada inválida, **404** equipamento inexistente, **409** conflito e **415** corpo sem o tipo de mídia JSON.

## Como evita a corrida entre duas requisições?

O intervalo é **[início, fim)**: uma nova reserva pode começar exatamente quando a anterior termina. A regra SQL detecta conflito se `inicio_existente < fim_novo` **e** `fim_existente > inicio_novo`, para o mesmo equipamento. Uma transação `BEGIN IMMEDIATE` garante que a checagem e a inserção ocorram na mesma janela exclusiva de escrita. Assim, a segunda requisição concorrente só verifica a agenda depois que a primeira termina sua transação.

## Testes

```bash
python -m unittest -v
```

A suíte sobe o servidor de verdade em portas livres e usa um banco descartável por teste. Exercita o contrato HTTP, a normalização de fuso, intervalos consecutivos, erros de entrada, concorrência e persistência.

## Escopo

É uma demonstração local, não um serviço pronto para produção. Não possui autenticação, gestão de usuários, alteração ou cancelamento de reservas. Use somente dados fictícios.
