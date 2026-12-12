import unittest
from intervals import merge, total_covered

class MergeTest(unittest.TestCase):
    def test_empty_and_single(self):
        self.assertEqual(merge([]), [])
        self.assertEqual(merge([(2, 5)]), [(2, 5)])
        self.assertEqual(merge([(3, 3)]), [(3, 3)])
    def test_sorted_disjoint_unchanged(self):
        self.assertEqual(merge([(1, 2), (4, 6), (9, 10)]), [(1, 2), (4, 6), (9, 10)])
    def test_unsorted_input_sorted_output(self):
        self.assertEqual(merge([(9, 10), (1, 2), (4, 6)]), [(1, 2), (4, 6), (9, 10)])
    def test_overlapping_merged(self):
        self.assertEqual(merge([(1, 4), (3, 6), (10, 12)]), [(1, 6), (10, 12)])
        self.assertEqual(merge([(1, 10), (2, 3), (4, 5)]), [(1, 10)])
    def test_touching_merged(self):
        self.assertEqual(merge([(1, 3), (3, 5)]), [(1, 5)])
        self.assertEqual(merge([(5, 7), (1, 3), (3, 5)]), [(1, 7)])
    def test_duplicates_and_negatives(self):
        self.assertEqual(merge([(1, 3), (1, 3)]), [(1, 3)])
        self.assertEqual(merge([(-5, -1), (-3, 0), (2, 2)]), [(-5, 0), (2, 2)])
    def test_list_pairs_accepted_tuples_returned(self):
        result = merge([[1, 3], [2, 4]])
        self.assertEqual(result, [(1, 4)])
        self.assertIsInstance(result[0], tuple)
    def test_invalid_interval(self):
        with self.assertRaises(ValueError):
            merge([(5, 2)])
        with self.assertRaises(ValueError):
            merge([(1, 2), (9, 4)])

class TotalCoveredTest(unittest.TestCase):
    def test_totals(self):
        self.assertEqual(total_covered([]), 0)
        self.assertEqual(total_covered([(1, 4)]), 3)
        self.assertEqual(total_covered([(1, 3), (5, 9)]), 6)
        self.assertEqual(total_covered([(2, 2)]), 0)
    def test_overlap_not_double_counted_and_invalid(self):
        self.assertEqual(total_covered([(1, 4), (3, 6), (6, 8)]), 7)
        with self.assertRaises(ValueError):
            total_covered([(3, 1)])

if __name__ == "__main__":
    unittest.main()
