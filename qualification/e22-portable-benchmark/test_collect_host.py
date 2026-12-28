import unittest
from collect_host import model_ok, common_flags, lane, selected, cpu_id_fields

class InventoryTests(unittest.TestCase):
    def test_identity(self):
        self.assertTrue(model_ok("PowerEdge R730xd"))
        self.assertTrue(model_ok("PowerEdge R730"))
        for x in (None, "PowerEdge R740xd", "HP Spectre", "VM", "R730"):
            self.assertFalse(model_ok(x))

    def test_intersection_excludes_unavailable_flags(self):
        sample = ("processor : 0\nflags : avx avx2 fma avx512f avx512bw\n\n"
                  "processor : 1\nflags : avx avx2 fma\n")
        self.assertEqual(common_flags(sample, [0, 1]), ["avx", "avx2", "fma"])
        self.assertEqual(lane(common_flags(sample, [0, 1])), "AVX2_ONLY")
        self.assertEqual(lane(common_flags(sample, [0])), "AVX2_AND_AVX512F_BW")
        self.assertIsNone(common_flags(sample, [2]))

    def test_missing_and_no_avx2(self):
        self.assertEqual(lane(None), "UNKNOWN")
        self.assertEqual(lane([]), "AVX2_UNSUPPORTED")
        self.assertIsNone(common_flags("", [0]))
        self.assertIsNone(common_flags("processor : 0\nflags : avx", []))

    def test_metadata_filter(self):
        self.assertEqual(cpu_id_fields("microcode : 1\nserial : private\nmodel : 79"),
                         ["microcode : 1", "model : 79"])
        self.assertEqual(selected("MemTotal: 123\nOther: secret", {"MemTotal"}),
                         ["MemTotal: 123"])

if __name__ == "__main__":
    unittest.main()
