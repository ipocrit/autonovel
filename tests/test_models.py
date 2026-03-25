import unittest

from autonovel.models import NovelRequest


class NovelRequestTests(unittest.TestCase):
    def test_from_dict_coerces_lists(self) -> None:
        request = NovelRequest.from_dict(
            {
                "premise": "测试 premise",
                "must_include": "高概念",
                "avoid": ["灌水", "空设定"],
            }
        )
        self.assertEqual(request.must_include, ["高概念"])
        self.assertEqual(request.avoid, ["灌水", "空设定"])

    def test_validate_rejects_empty_premise(self) -> None:
        with self.assertRaises(ValueError):
            NovelRequest.from_dict({"premise": ""})


if __name__ == "__main__":
    unittest.main()

