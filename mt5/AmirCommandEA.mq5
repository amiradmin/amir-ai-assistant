#property strict
#property version "2.00"
// Telemetry only. No order execution or command claiming.
input string BaseUrl="http://127.0.0.1:8030";
input string CollectorToken="";
input int ServerUtcOffsetMinutes=120;
string J(string s){
   StringReplace(s,"\\","\\\\");
   StringReplace(s,"\"","\\\"");
   StringReplace(s,"\r","\\r");
   StringReplace(s,"\n","\\n");
   StringReplace(s,"\t","\\t");
   return "\""+s+"\"";
}
string N(double v){return DoubleToString(v,8);}
int OnInit(){
   if(CollectorToken=="" || (ServerUtcOffsetMinutes!=120 && ServerUtcOffsetMinutes!=180)) return INIT_PARAMETERS_INCORRECT;
   EventSetTimer(10);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();}
void OnTimer(){
   MqlTick tick={};
   SymbolInfoTick(_Symbol,tick);
   string positions="[";
   int total=PositionsTotal();
   if(total>500){Print("Too many positions for telemetry");return;}
   int included=0;
   for(int i=0;i<total;i++){
      ulong ticket=PositionGetTicket(i);
      if(ticket==0)continue;
      if(included++>0)positions+=",";
      positions+="{\"ticket\":"+J((string)ticket)+",\"symbol\":"+J(PositionGetString(POSITION_SYMBOL))+
      ",\"side\":"+J(PositionGetInteger(POSITION_TYPE)==POSITION_TYPE_BUY?"BUY":"SELL")+
      ",\"volume\":"+N(PositionGetDouble(POSITION_VOLUME))+",\"entry\":"+N(PositionGetDouble(POSITION_PRICE_OPEN))+
      ",\"sl\":"+N(PositionGetDouble(POSITION_SL))+",\"tp\":"+N(PositionGetDouble(POSITION_TP))+
      ",\"profit\":"+N(PositionGetDouble(POSITION_PROFIT))+"}";
   }
   positions+="]";
   long mode=AccountInfoInteger(ACCOUNT_TRADE_MODE);
   string body="{\"account\":"+J((string)AccountInfoInteger(ACCOUNT_LOGIN))+
   ",\"server\":"+J(AccountInfoString(ACCOUNT_SERVER))+",\"currency\":"+J(AccountInfoString(ACCOUNT_CURRENCY))+
   ",\"mode\":"+J(mode==ACCOUNT_TRADE_MODE_REAL?"REAL":mode==ACCOUNT_TRADE_MODE_DEMO?"DEMO":"CONTEST")+
   ",\"symbol\":"+J(_Symbol)+",\"balance\":"+N(AccountInfoDouble(ACCOUNT_BALANCE))+
   ",\"equity\":"+N(AccountInfoDouble(ACCOUNT_EQUITY))+",\"margin\":"+N(AccountInfoDouble(ACCOUNT_MARGIN))+
   ",\"free_margin\":"+N(AccountInfoDouble(ACCOUNT_MARGIN_FREE))+",\"profit\":"+N(AccountInfoDouble(ACCOUNT_PROFIT))+
   ",\"bid\":"+N(tick.bid)+",\"ask\":"+N(tick.ask)+
   ",\"quote_time\":"+(string)(tick.time>0?(long)tick.time-ServerUtcOffsetMinutes*60:0)+
   ",\"connected\":"+(TerminalInfoInteger(TERMINAL_CONNECTED)?"true":"false")+",\"positions\":"+positions+"}";
   char data[],result[];
   string response;
   int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(size>0)ArrayResize(data,size-1);
   int status=WebRequest("POST",BaseUrl+"/ea/telemetry","Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",5000,data,result,response);
   if(status!=200)Print("Telemetry HTTP ",status," error ",GetLastError());
}
