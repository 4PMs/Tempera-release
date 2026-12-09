from tempera.state.openapi_document import render_openapi_markdown


def test_openapi_markdown_preserves_contract_details_without_resolution():
    body = {
        "openapi": "3.0.3",
        "info": {"title": "Records", "version": "1"},
        "servers": [{"url": "https://api.example.test/v1"}],
        "paths": {
            "/records": {
                "post": {
                    "summary": "Create record",
                    "requestBody": {"required": True, "content": {"application/json": {
                        "schema": {"type": "object", "required": ["name"], "properties": {
                            "name": {"type": "string"}, "state": {"type": "string", "enum": ["draft", "published"]},
                        }}
                    }}},
                    "responses": {"201": {"description": "Created", "content": {"application/json": {
                        "schema": {"type": "object", "properties": {"id": {"type": "integer"}}}
                    }}}},
                }
            }
        },
    }
    output = render_openapi_markdown(__import__("json").dumps(body))
    assert output is not None
    for marker in ("https://api.example.test/v1", "POST /records", "Create record", "name", "required", "draft", "published", "201", "Created", "id"):
        assert marker in output


def test_openapi_markdown_rejects_non_openapi_input():
    assert render_openapi_markdown('{"paths": {"/records": {}}}') is None
