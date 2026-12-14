import struct
import unittest

import app


def read_c_string(data, offset):
    end = data.index(b"\0", offset)
    return data[offset:end].decode("ascii"), end + 1


class SorGenerationTests(unittest.TestCase):
    def test_creates_consistent_rev2_blocks_and_sample_data(self):
        content = app.make_sor(
            1.0,
            1550,
            1.4682,
            0.2,
            [(250.0, 0.15, -45.0, "Splice")],
        )

        name, position = read_c_string(content, 0)
        self.assertEqual(name, "Map")
        revision, map_size, block_count = struct.unpack_from("<HiH", content, position)
        self.assertEqual((revision, block_count), (200, 7))
        position += 8

        entries = []
        for _ in range(block_count - 1):
            name, position = read_c_string(content, position)
            block_revision, size = struct.unpack_from("<Hi", content, position)
            position += 6
            entries.append((name, block_revision, size))
        self.assertEqual(position, map_size)

        block_position = map_size
        for name, block_revision, size in entries:
            block_name, _ = read_c_string(content, block_position)
            self.assertEqual((block_name, block_revision), (name, 200))
            block_position += size
        self.assertEqual(block_position, len(content))

        data_position = map_size + sum(size for name, _, size in entries[:3])
        block_name, data_position = read_c_string(content, data_position)
        self.assertEqual(block_name, "DataPts")
        point_count, trace_count, trace_points, scale = struct.unpack_from(
            "<ihiH", content, data_position
        )
        self.assertEqual(trace_count, 1)
        self.assertEqual(point_count, trace_points)
        self.assertEqual(scale, app.SCALE_FACTOR)
        self.assertEqual(entries[3][2] - len(b"DataPts\0"), 12 + 2 * point_count)

    def test_rejects_invalid_events(self):
        with self.assertRaises(ValueError):
            app.parse_events("1000,0.2,-90,Too reflective", 5000)
        with self.assertRaises(ValueError):
            app.parse_events("5000,0.2,,At cable end", 5000)


if __name__ == "__main__":
    unittest.main()
