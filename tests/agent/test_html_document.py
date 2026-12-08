import unittest

from tempera.state.html_document import extract_html_document


class HtmlDocumentTests(unittest.TestCase):
    def test_extracts_ordered_document_blocks_and_table_cells(self):
        document = extract_html_document(
            b"""<html><head><title>Guide</title></head><body>
            <h1>Guide</h1><p>Intro text.</p>
            <ul><li>First</li><li>Second</li></ul>
            <table><tr><th>Name</th><th>State</th></tr>
            <tr><td>A</td><td>Ready</td></tr></table>
            </body></html>"""
        )
        self.assertIsNotNone(document)
        assert document is not None
        self.assertEqual(document["title"], "Guide")
        self.assertEqual([block["type"] for block in document["blocks"]],
                         ["heading", "paragraph", "list", "table"])
        self.assertEqual(document["blocks"][0]["level"], 1)
        self.assertEqual(document["blocks"][2]["items"], ["First", "Second"])
        self.assertEqual(document["blocks"][3]["headers"], ["Name", "State"])
        self.assertEqual(document["blocks"][3]["rows"][1], ["A", "Ready"])

    def test_does_not_parse_plain_text_or_execute_external_resources(self):
        self.assertIsNone(extract_html_document("plain text"))
        document = extract_html_document(
            '<p>Safe</p><script src="https://example.test/remote.js"></script>'
        )
        self.assertEqual(document["blocks"], [{"type": "paragraph", "text": "Safe"}])

