import unittest
from investment_data import broad_group
from business_hierarchy import build
class TechnologyGroupsTests(unittest.TestCase):
 def test_small_slices_and_fund_technology_count_once(self):
  rows=[('Semiconductors',30),('Broad technology',20),('Healthcare',25),('Cybersecurity',5),('Utilities',10),('Cash',10)]
  parents=build(rows,[])
  tech=next(x for x in parents if x['name']=='Technology')
  self.assertEqual(tech['value'],55)
  self.assertEqual(sum(x['value'] for x in tech['children']),55)
  self.assertEqual(sum(x['value'] for x in parents),100)
  self.assertEqual(parents[-1]['name'],'Cash')
 def test_no_tech_and_broad_ai_concentration(self):
  self.assertEqual([x['name'] for x in build([('Healthcare',100)],[])],['Health'])
  self.assertEqual(broad_group('Cybersecurity'),'Technology')
  self.assertEqual(broad_group('AI & data-center infrastructure'),'Technology')
