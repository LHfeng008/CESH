from dataclasses import dataclass
from urllib.parse import urlencode

@dataclass(frozen=True)
class Feed:
    source: str
    market: str
    kind: str
    url: str
    cadence: int
    body: dict | None = None

    @property
    def key(self):
        return "/".join((self.source,self.market,self.kind))

def query(host,route,**params):
    return host+route+("?"+urlencode(params) if params else "")

# Fixed mainnet allowlist; symbols do not establish cross-market identity.
POOLS={
 "ethereum":("eth","eip155:1","0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc","0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48","https://ethereum-rpc.publicnode.com"),
 "base":("base","eip155:8453","0x2df380544b88adb3ad0a94100dcc45fd705aae2d","0x07b3d902783c3c12b077508c3b5c00113d1291d0","https://mainnet.base.org"),
 "bsc":("bsc","eip155:56","0x172fcd41e0913e95784454622d1c3724f546f849","0x55d398326f99059ff775485246999027b3197955","https://bsc-dataseed.bnbchain.org"),
 "solana":("solana","solana:mainnet","4jMyuPXzdcK9y2h3RZVNYLvyqvE1RighzCsbwQYVt6NR","ATSgEAfycVBsUFTZ4ncryqnpphh6WckJnywc8fEKpump","https://api.mainnet-beta.solana.com")}

def catalog():
    feeds=[]
    def add(source,market,host,prefix,routes):
        for kind,path,seconds,params in routes:
            feeds.append(Feed(source,market,kind,query(host,prefix+path,**params),seconds))
    sym={"symbol":"BTCUSDT"}
    bars=dict(sym,interval="1m",limit=6)
    add("BinanceSpot","BTCUSDT","https://data-api.binance.vision","/api/v3/",[
        ("instruments","exchangeInfo",3600,sym),("price","ticker/price",60,sym),
        ("ticker","ticker/24hr",60,sym),("bars","klines",60,bars),
        ("trades","trades",60,dict(sym,limit=10)),("book","depth",120,dict(sym,limit=10))])
    add("BinanceUSD","BTCUSDT","https://fapi.binance.com","/fapi/v1/",[
        ("instruments","exchangeInfo",3600,{}),("mark","premiumIndex",60,sym),
        ("oi","openInterest",300,sym),("funding","fundingRate",600,dict(sym,limit=2)),
        ("bars","klines",60,bars)])
    add("BinanceUSD","BTCUSDT","https://fapi.binance.com","/futures/data/",[
        ("taker","takerlongshortRatio",300,dict(sym,period="5m",limit=2))])
    for market,typ in [("BTC-USDT","SPOT"),("BTC-USDT-SWAP","SWAP")]:
        pair={"instId":market}
        common=[("instruments","public/instruments",3600,dict(pair,instType=typ)),
                ("ticker","market/ticker",60,pair),("bars","market/candles",60,dict(pair,bar="1m",limit=6))]
        extra=[("book","market/books",120,dict(pair,sz=10)),("trades","market/trades",60,dict(pair,limit=10))] if typ=="SPOT" else [
            ("oi","public/open-interest",300,dict(pair,instType=typ)),("funding","public/funding-rate",600,pair)]
        add("OKX",market,"https://www.okx.com","/api/v5/",common+extra)
    dated="BTC-USD-261225"
    pair={"instId":dated}
    add("OKX",dated,"https://www.okx.com","/api/v5/",[
        ("instruments","public/instruments",3600,dict(pair,instType="FUTURES")),("ticker","market/ticker",60,pair),
        ("oi","public/open-interest",300,dict(pair,instType="FUTURES")),("bars","market/candles",60,dict(pair,bar="1m",limit=6))])
    for chain,(network,_,pool,token,rpc) in POOLS.items():
        feeds.append(Feed("DEXScreener",chain,"pool",f"https://api.dexscreener.com/latest/dex/pairs/{chain}/{pool}",180))
        base=f"https://api.geckoterminal.com/api/v2/networks/{network}/pools/{pool}"
        feeds.extend([Feed("GeckoTerminal",chain,"pool",base,180),
                      Feed("GeckoTerminal",chain,"bars",base+"/ohlcv/minute?aggregate=1&limit=10&currency=usd",300)])
        sol=chain=="solana"
        requests=[("network","getGenesisHash" if sol else "eth_chainId",[]),("height","getSlot" if sol else "eth_blockNumber",[])]
        for kind,address in [("pool_state",pool),("contract_state",token)]:
            requests.append((kind,"getAccountInfo" if sol else "eth_getCode",
                [address,{"encoding":"base64","commitment":"finalized","dataSlice":{"offset":0,"length":64}}] if sol else [address,"latest"]))
        if not sol:
            requests.append(("historic_state","eth_getStorageAt",[pool,"0x0","finalized"]))
        for kind,method,params in requests:
            feeds.append(Feed("RPC-"+chain,chain,kind,rpc,900,dict(jsonrpc="2.0",id=1,method=method,params=params)))
    return feeds

def sockets():
    return [Feed("BinanceSpot","BTCUSDT","ws","wss://data-stream.binance.vision:443/ws/btcusdt@ticker",5),
            Feed("BinanceUSD","BTCUSDT","ws","wss://fstream.binance.com/market/ws/btcusdt@ticker",5),
            Feed("OKX","BTC-USDT","ws","wss://ws.okx.com:443/ws/v5/public",5)]
