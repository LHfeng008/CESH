import unittest,asyncio
from unittest.mock import patch,AsyncMock
from fastapi import HTTPException
from alpha_api import switch

class SwitchTest(unittest.TestCase):
    def send(self,body,origin='http://127.0.0.1:8765',marker='1'):
        request=AsyncMock()
        request.headers={'origin':origin,'x-cesh-research':marker}
        request.json.return_value=body
        return asyncio.run(switch(request))

    @patch('alpha_api.toggle')
    def test_switch(self,update):
        for k in range(1,6):
            key='AH0'+str(k)
            self.assertTrue(self.send({'id':key,'enabled':False})['ok'])
            update.assert_called_with(key,False)

    @patch('alpha_api.toggle')
    def test_deny(self,update):
        body={'id':'AH02','enabled':False}
        for origin,marker in [('https://example.org','1'),('http://127.0.0.1:8765','')]:
            with self.assertRaises(HTTPException) as ex:
                self.send(body,origin,marker)
            self.assertEqual(ex.exception.status_code,403)
        with self.assertRaises(HTTPException) as ex:self.send(dict(body,extra=True))
        self.assertEqual(ex.exception.status_code,422)
        update.assert_not_called()
