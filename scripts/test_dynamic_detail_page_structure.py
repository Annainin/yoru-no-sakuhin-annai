import unittest

from scripts.validate_catalog import page_structure_errors


class DynamicDetailPageStructureTests(unittest.TestCase):
    def test_work_page_has_all_required_hooks_and_shared_script(self):
        html = '''
        <h1 id="detailTitle"></h1>
        <div id="detailPerformers"></div>
        <dl id="detailSpecs"></dl>
        <a id="detailSource"></a>
        <div id="relatedGrid"></div>
        <script src="app.js?v=6.3.54" defer></script>
        '''
        self.assertEqual(page_structure_errors(
            html, ("detailTitle", "detailPerformers", "detailSpecs", "detailSource", "relatedGrid")
        ), [])

    def test_performer_page_has_all_required_hooks_and_shared_script(self):
        html = '''
        <h2 id="actorName"></h2>
        <p id="actorSource"></p>
        <p id="actorStatus"></p>
        <span id="actorWorkCount"></span>
        <div id="actorWorks"></div>
        <script src="app.js" defer></script>
        '''
        self.assertEqual(page_structure_errors(
            html, ("actorName", "actorSource", "actorStatus", "actorWorkCount", "actorWorks")
        ), [])

    def test_legacy_static_detail_page_is_allowed(self):
        html = '<h1>作品詳細</h1><p>メーカー公式情報を掲載</p>'
        self.assertEqual(page_structure_errors(
            html, ("detailTitle", "detailPerformers", "detailSpecs", "detailSource", "relatedGrid")
        ), [])

    def test_missing_dynamic_hook_is_reported(self):
        html = '<h1 id="detailTitle"></h1><script src="app.js"></script>'
        self.assertEqual(
            page_structure_errors(html, ("detailTitle", "relatedGrid")),
            ["missing required element id: relatedGrid"],
        )

    def test_missing_shared_script_is_reported(self):
        html = '<h1 id="actorName"></h1>'
        self.assertEqual(
            page_structure_errors(html, ("actorName",)),
            ["shared app.js script is missing"],
        )


if __name__ == "__main__":
    unittest.main()
