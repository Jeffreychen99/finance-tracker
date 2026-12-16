import unittest
from business_hierarchy import build
class BusinessHierarchyTests(unittest.TestCase):
 def test_groups_conserve_value_and_unmapped_is_only_remainder(self):
  rows=[('Semiconductors',20),('Broad technology',15),('Energy',10),('Utilities',5),('Real estate',5),('Financial services',10),('Unmapped remainder',15),('Unknown',5),('Cash',15)]
  groups=build(rows,[{'ticker':'FUND','value':15,'reason':'Partial holdings coverage'}]);by={x['name']:x for x in groups}
  self.assertEqual(sum(x['value'] for x in groups),100)
  self.assertEqual(by['Energy & utilities']['value'],15)
  self.assertEqual(by['Technology']['value'],35)
  self.assertEqual(by['Finance & property']['value'],15)
  self.assertEqual(by['Unmapped remainder']['value'],20)
  self.assertEqual(by['Unmapped remainder']['children'][0]['value'],15)
  for group in groups:self.assertEqual(group['value'],sum(x['value'] for x in group['children']))
 def test_empty(self):self.assertEqual(build([],[]),[])
