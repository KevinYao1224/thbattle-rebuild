import ast
import unittest

from src.catalog import THB, character_rows, classes, deck_counts, handler_gaps


class CatalogTests(unittest.TestCase):
    def test_reprints_and_empty_debug_override_preserve_both_decks(self):
        module = ast.parse('''
card_definition: list = [(Alpha, S, A), (Alpha, S, A), (Beta, S, A)]
card_definition: list = [] * 1000 or card_definition
kof_card_definition: list = [(Beta, D, 3)]
''')
        standard, duel = deck_counts(module)
        self.assertEqual(standard, {'Alpha': 2, 'Beta': 1})
        self.assertEqual(duel, {'Beta': 1})

    def test_dynamic_deck_cannot_silently_reuse_old_count(self):
        module = ast.parse('''
card_definition = [(Alpha, S, A)]
card_definition = make_deck() or card_definition
kof_card_definition = []
''')
        with self.assertRaisesRegex(ValueError, 'card_definition'):
            deck_counts(module)

    def test_unregistered_variants_are_indexed_but_not_in_random_pools(self):
        modules = {
            THB + 'characters/__init__.py': ast.parse('from . import current'),
            THB + 'characters/current.py': ast.parse('''
@register_character_to('common', '-kof')
class Active(Character): pass
# @register_character_to('kof')
class Inactive(Character): pass
'''),
            THB + 'characters/draft.py': ast.parse('''
@register_character_to('common')
class Draft(Character): pass
'''),
        }
        self.assertEqual({cls.name: tags for _, cls, tags in character_rows(modules)}, {
            'Active': ['common', '-kof'], 'Inactive': [], 'Draft': [],
        })

    def test_missing_order_targets_are_distinct_from_late_declarations(self):
        module = ast.parse('''
class First:
    execute_before = ['Later', 'Removed']
    execute_after = ['Missing']
class Later: pass
''')
        gaps = handler_gaps(list(classes({'events.py': module}, '')))
        self.assertEqual([(field, target) for _, field, target in gaps],
                         [('execute_before', 'Removed'), ('execute_after', 'Missing')])
