
import os
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

import tools.services as export_module


@override_settings(CACHE_OBJECT_TTL=300)
class TestCreateMasterDataExport(SimpleTestCase):
    """Test case fro export master data using cache"""

    def setUp(self):
        self.cache_patcher = patch.object(export_module, "cache")
        self.connection_patcher = patch.object(export_module, "connection")
        self.dictfetchall_patcher = patch.object(
            export_module, "dictfetchall"
        )
        self.compress_patcher = patch.object(
            export_module.pyminizip, "compress"
        )
        self.password_patcher = patch.object(
            export_module.ToolsConfig,
            "get_master_data_password",
            return_value="test-password",
        )

        self.mock_cache = self.cache_patcher.start()
        self.mock_connection = self.connection_patcher.start()
        self.mock_dictfetchall = self.dictfetchall_patcher.start()
        self.mock_compress = self.compress_patcher.start()
        self.password_patcher.start()

        self.addCleanup(self.cache_patcher.stop)
        self.addCleanup(self.connection_patcher.stop)
        self.addCleanup(self.dictfetchall_patcher.stop)
        self.addCleanup(self.compress_patcher.stop)
        self.addCleanup(self.password_patcher.stop)

        # Mock database cursor
        self.mock_connection.vendor = "postgresql"

        self.mock_cursor = MagicMock()
        self.mock_connection.cursor.return_value.__enter__.return_value = (
            self.mock_cursor
        )

        # Mock database results
        self.mock_dictfetchall.return_value = [
            {"id": 1, "name": "Test"}
        ]

        # Simulate ZIP compression by creating an output file
        def fake_compress(input_file, prefix, output_file, password, level):
            with open(output_file, "wb") as f:
                f.write(b"fake zip content")

        self.mock_compress.side_effect = fake_compress

        self.zip_files = []

    def tearDown(self):
        for file_path in self.zip_files:
            if os.path.exists(file_path):
                os.remove(file_path)

    def execute_export(self):
        result = export_module.create_master_data_export(
            user=MagicMock()
        )
        self.zip_files.append(result.name)
        return result

    def test_cache_miss_executes_queries_and_stores_results(self):
        """Cache MISS: SQL queries are executed and results are cached."""

        self.mock_cache.get.return_value = None

        result = self.execute_export()

        # 17 master data queries must be executed
        self.assertEqual(self.mock_cursor.execute.call_count, 18)

        # Results must be fetched for each query
        self.assertEqual(self.mock_dictfetchall.call_count, 18)

        # Results must be stored in cache
        self.mock_cache.set.assert_called_once()

        args = self.mock_cache.set.call_args

        self.assertEqual(args.args[0], "master_data_export")
        self.assertEqual(args.args[1], {
            key: [{"id": 1, "name": "Test"}]
            for key in [
                "confirmationTypes",
                "controls",
                "education",
                "familyTypes",
                "hf",
                "identificationTypes",
                "languages",
                "locations",
                "officers",
                "payers",
                "products",
                "professions",
                "relations",
                "phoneDefaults",
                "genders",
                "programs",
                "cheques",
                "ModuleConfiguration"
            ]
        })
        self.assertEqual(args.kwargs["timeout"], 300)

        # ZIP file must be generated
        self.assertTrue(os.path.exists(result.name))

    def test_cache_hit_skips_database_queries(self):
        """Cache HIT: SQL queries are skipped and cached data is reused."""

        cached_results = {
            "confirmationTypes": [
                {"ConfirmationTypeCode": "C1"}
            ],
            "locations": [
                {"LocationId": 1, "LocationName": "Yaounde"}
            ],
        }

        self.mock_cache.get.return_value = cached_results

        result = self.execute_export()

        # No database query must be executed
        self.mock_cursor.execute.assert_not_called()
        self.mock_dictfetchall.assert_not_called()

        # Cache must not be updated
        self.mock_cache.set.assert_not_called()

        # ZIP must still be generated
        self.assertTrue(os.path.exists(result.name))
        self.mock_compress.assert_called_once()

    def test_zip_compression_uses_expected_parameters(self):
        """ZIP compression must use the configured password and level 5."""

        self.mock_cache.get.return_value = {
            "confirmationTypes": []
        }

        self.execute_export()

        self.mock_compress.assert_called_once()

        args = self.mock_compress.call_args.args

        self.assertTrue(args[0].endswith("MasterData.txt"))
        self.assertEqual(args[1], "")
        self.assertTrue(args[2].endswith(".zip"))
        self.assertEqual(args[3], "test-password")
        self.assertEqual(args[4], 5)
