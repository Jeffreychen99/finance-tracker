import unittest
from unittest.mock import patch
import ai_tools

class NewsRatingsTests(unittest.TestCase):
    def test_dedicated_research_attaches_sourced_stance(self):
        result={'data':{'stories':[{'assets':[{'name':'Example','street':'Not verified','rating_url':''}]}]}}
        answer={'data':{'classifications':[{'name':'Example','view':'Broker: Buy, Sep 17','url':'https://example.com/research','stance':'Positive'}]}}
        with patch.object(ai_tools.llm_client,'request_json',return_value=answer) as request:
            ai_tools.enrich_news_ratings(':memory:',result)
        asset=result['data']['stories'][0]['assets'][0]
        self.assertEqual(asset['street_tone'],'Positive')
        self.assertEqual(asset['rating_url'],'https://example.com/research')
        self.assertTrue(request.call_args.kwargs['web_search'])
        self.assertEqual(request.call_args.args[2]['assets'],['Example'])
    def test_research_failure_preserves_existing_verified_rating(self):
        result={'data':{'stories':[{'assets':[{'name':'Example','street':'Broker: Hold','rating_url':'https://example.com/research'}]}]}}
        with patch.object(ai_tools.llm_client,'request_json',side_effect=RuntimeError('timeout')):
            ai_tools.enrich_news_ratings(':memory:',result)
        self.assertEqual(result['data']['stories'][0]['assets'][0]['street'],'Broker: Hold')
