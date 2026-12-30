#property version "1.20"
#include <Trade/Trade.mqh>

input double Lot       = 0.01;
input int    MaxTrades = 3;
input double BasketTP  = 3.0;
input double BasketSL  = 3.0;
input double DailyLoss = 10.0;
input double MinADX    = 22.0;
input bool   AllowLive = false;
input long   Magic     = 772026;
input bool   AutoTune  = true;
input string TunerURL  = "http://127.0.0.1:8765";

CTrade trade;
int hFast, hSlow, hH1, hADX;
bool running = false, tunerAllows = true;
datetime nextEntry = 0;
ulong nextPoll = 0;
string status = "Bot is stopped", tune = "Tuner: using inputs";
double curADX, curTP, curSL;

int OnInit()
{
   if(!AllowLive && AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
   {
      Alert("GoldPilot: live account blocked. Test on demo first.");
      return INIT_FAILED;
   }
   curADX = MinADX; curTP = BasketTP; curSL = BasketSL;
   hFast = iMA(_Symbol, PERIOD_M5, 9, 0, MODE_EMA, PRICE_CLOSE);
   hSlow = iMA(_Symbol, PERIOD_M5, 21, 0, MODE_EMA, PRICE_CLOSE);
   hH1 = iMA(_Symbol, PERIOD_H1, 50, 0, MODE_EMA, PRICE_CLOSE);
   hADX = iADX(_Symbol, PERIOD_M5, 14);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE || hH1 == INVALID_HANDLE || hADX == INVALID_HANDLE)
      return INIT_FAILED;
   trade.SetExpertMagicNumber(Magic);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetDeviationInPoints(30);
   Button("gp_start", "START", 10, clrSeaGreen);
   Button("gp_stop", "STOP", 120, clrFireBrick);
   Button("gp_close", "CLOSE ALL", 230, clrDimGray);
   EventSetTimer(1);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
   ObjectsDeleteAll(0, "gp_");
   Comment("");
}

void Button(string name, string text, int x, color bg)
{
   ObjectCreate(0, name, OBJ_BUTTON, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_LOWER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, 50);
   ObjectSetInteger(0, name, OBJPROP_XSIZE, 100);
   ObjectSetInteger(0, name, OBJPROP_YSIZE, 40);
   ObjectSetInteger(0, name, OBJPROP_BGCOLOR, bg);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clrWhite);
   ObjectSetString(0, name, OBJPROP_TEXT, text);
}

void OnChartEvent(const int id, const long &lparam, const double &dparam, const string &sparam)
{
   if(id != CHARTEVENT_OBJECT_CLICK) return;
   if(sparam == "gp_start") { running = true; status = "Scanning the market"; }
   if(sparam == "gp_stop")  { running = false; status = "Stopped. Open trades still managed."; }
   if(sparam == "gp_close") { running = false; CloseAll(); status = "Close all sent"; }
   ObjectSetInteger(0, sparam, OBJPROP_STATE, false);
}

// Reads "trade,adx,tp,sl" from the Termux tuner. Values are limited to safe ranges.
void Poll()
{
   char data[], result[];
   string headers, parts[];
   int code = WebRequest("GET", TunerURL, "", 3000, data, result, headers);
   if(code != 200 || StringSplit(CharArrayToString(result), ',', parts) != 4)
   {
      tunerAllows = true; curADX = MinADX; curTP = BasketTP; curSL = BasketSL;
      tune = "Tuner: offline, using inputs";
      return;
   }
   tunerAllows = StringToInteger(parts[0]) == 1;
   curADX = MathMax(18.0, MathMin(35.0, StringToDouble(parts[1])));
   curTP = MathMax(2.0, MathMin(6.0, StringToDouble(parts[2])));
   curSL = MathMax(1.0, MathMin(BasketSL, StringToDouble(parts[3])));
   tune = StringFormat("Tuner: %s  ADX %.0f  TP %.1f  SL %.1f", tunerAllows ? "TRADE" : "PAUSE", curADX, curTP, curSL);
}

bool Mine(int i)
{
   return PositionGetTicket(i) > 0 && PositionGetString(POSITION_SYMBOL) == _Symbol
          && PositionGetInteger(POSITION_MAGIC) == Magic;
}

void CloseAll()
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(Mine(i)) trade.PositionClose((ulong)PositionGetInteger(POSITION_TICKET));
}

double TodayClosed()
{
   double sum = 0;
   HistorySelect(iTime(_Symbol, PERIOD_D1, 0), TimeCurrent() + 60);
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
   {
      ulong d = HistoryDealGetTicket(i);
      if(HistoryDealGetInteger(d, DEAL_MAGIC) != Magic || HistoryDealGetString(d, DEAL_SYMBOL) != _Symbol) continue;
      sum += HistoryDealGetDouble(d, DEAL_PROFIT) + HistoryDealGetDouble(d, DEAL_SWAP)
             + HistoryDealGetDouble(d, DEAL_COMMISSION);
   }
   return sum;
}

// 1 = buy, -1 = sell, 0 = wait. All checks use closed candles.
int Signal()
{
   double fast[1], slow[1], h1[2], adx[1], plus[1], minus[1];
   if(CopyBuffer(hFast, 0, 1, 1, fast) != 1 || CopyBuffer(hSlow, 0, 1, 1, slow) != 1) return 0;
   if(CopyBuffer(hH1, 0, 1, 2, h1) != 2 || CopyBuffer(hADX, 0, 1, 1, adx) != 1) return 0;
   if(CopyBuffer(hADX, 1, 1, 1, plus) != 1 || CopyBuffer(hADX, 2, 1, 1, minus) != 1) return 0;
   if(adx[0] < curADX) return 0;

   double o = iOpen(_Symbol, PERIOD_M5, 1), c = iClose(_Symbol, PERIOD_M5, 1);
   double hc = iClose(_Symbol, PERIOD_H1, 1);
   if(fast[0] > slow[0] && c > o && plus[0] > minus[0] && hc > h1[1] && h1[1] > h1[0]) return 1;
   if(fast[0] < slow[0] && c < o && minus[0] > plus[0] && hc < h1[1] && h1[1] < h1[0]) return -1;
   return 0;
}

void Open(bool buy)
{
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double tickSize = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tickValue <= 0) return;
   double dist = curSL / MaxTrades / (tickValue * Lot) * tickSize;
   dist = MathMax(dist, SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point);
   for(int i = 0; i < MaxTrades; i++)
   {
      double price = SymbolInfoDouble(_Symbol, buy ? SYMBOL_ASK : SYMBOL_BID);
      double margin;
      if(!OrderCalcMargin(buy ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, _Symbol, Lot, price, margin)) break;
      if(margin > AccountInfoDouble(ACCOUNT_MARGIN_FREE) * 0.5) { status = "Not enough margin"; break; }
      double sl = NormalizeDouble(buy ? price - dist : price + dist, _Digits);
      bool sent = buy ? trade.Buy(Lot, _Symbol, price, sl) : trade.Sell(Lot, _Symbol, price, sl);
      if(!sent || trade.ResultRetcode() != TRADE_RETCODE_DONE)
      {
         status = "Order rejected: " + trade.ResultRetcodeDescription();
         break;
      }
   }
   nextEntry = TimeCurrent() + PeriodSeconds(PERIOD_M5);
}

void OnTimer()
{
   int count = 0;
   double floating = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(Mine(i)) { count++; floating += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP); }

   // Settings change only between baskets.
   if(AutoTune && count == 0 && GetTickCount64() >= nextPoll)
   {
      Poll();
      nextPoll = GetTickCount64() + 60000;
   }

   double day = TodayClosed() + floating;

   if(day <= -DailyLoss)
   {
      CloseAll();
      running = false;
      status = "Daily loss limit reached";
   }
   else if(count > 0)
   {
      if(floating >= curTP || floating <= -curSL) CloseAll();
   }
   else if(running && tunerAllows && TimeCurrent() >= nextEntry)
   {
      int s = Signal();
      if(s != 0) Open(s > 0);
   }

   Comment("GoldPilot  ", running ? "RUNNING" : "STOPPED", "\n", status, "\n", tune,
           "\nTrades: ", count, "  Floating: ", DoubleToString(floating, 2),
           "\nToday: ", DoubleToString(day, 2));
   ChartRedraw();
}
