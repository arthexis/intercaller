import unittest

from contextual_templates import check_collisions, signature


class TemplateTests(unittest.TestCase):
    def test_whitespace_and_fragment_boundaries_collide(self):
        with self.assertRaisesRegex(ValueError, 'first and second'):
            check_collisions([('first', ['WITHIN OCPP', ' CHIME OK']),
                              ('second', ['WITH INOCPPCHIMEOK'])])

    def test_operand_classes_and_values(self):
        self.assertEqual(signature(['ADDRESS ', ('scalar',)]),
                         signature(['ADD RESS', ('scalar',)]))
        check_collisions([('scalar', ['ADDRESS', ('scalar',)]),
                          ('expression', ['ADDRESS', ('expression',)]),
                          ('element', ['ADDRESS', ('array-element',)]),
                          ('whole-array', ['ADDRESS', ('array-variable',)])])
        with self.assertRaises(ValueError):
            check_collisions([('one', ['ADDRESS', ('scalar',)]),
                              ('two', ['ADD RESS', ('scalar',)])])

    def test_reject_malformed_declarations(self):
        for parts in ([], ['  '], [('scalar',)], ['X', ('scalar',), ('scalar',)],
                      ['X', ('unknown',)], ['X', ('array',)], ['X', ([],)], ['X- Y'], ['lowercase']):
            with self.subTest(parts=parts), self.assertRaises(ValueError):
                signature(parts)


if __name__ == '__main__':
    unittest.main()
