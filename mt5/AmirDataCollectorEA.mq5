#property strict
#property version "1.05"
// Market-data collector only. No trade functions.
input string Endpoint="http://127.0.0.1:8030/bars";
input string CollectorToken="";
input string LiveChartEndpoint="http://127.0.0.1:8030/live-chart/candles";
input bool PublishLiveChart=true;
input string TelemetryEndpoint="http://127.0.0.1:8030/ea/telemetry";
input bool PublishPositions=true;
input int ServerUtcOffsetMinutes=0; // 0 = LiteFinance seasonal time; 120/180 = explicit fixed offset.
input int HistoryBars=600;
ENUM_TIMEFRAMES frames[]={PERIOD_M1,PERIOD_M5,PERIOD_M15,PERIOD_H1,PERIOD_H4};
string names[]={"M1","M5","M15","H1","H4"};
datetime sent[5];
int LastSunday(const int year,const int month){
   MqlDateTime date={};
   date.year=year;
   date.mon=month;
   date.day=31; // March and October both have 31 days.
   datetime monthEnd=StructToTime(date);
   TimeToStruct(monthEnd,date);
   return 31-date.day_of_week;
}
int OffsetForBar(const datetime brokerTime){
   if(ServerUtcOffsetMinutes!=0) return ServerUtcOffsetMinutes;
   MqlDateTime date={};
   TimeToStruct(brokerTime,date);
   // LiteFinance switches on Sunday, outside the XAUUSD trading session.
   bool summer=(date.mon>3 && date.mon<10)
      || (date.mon==3 && date.day>=LastSunday(date.year,3))
      || (date.mon==10 && date.day<LastSunday(date.year,10));
   return summer?180:120;
}
int OnInit(){
   if(CollectorToken=="" || (ServerUtcOffsetMinutes!=0 && ServerUtcOffsetMinutes!=120 && ServerUtcOffsetMinutes!=180)) return INIT_PARAMETERS_INCORRECT;
   EventSetTimer(1);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();}
void OnTimer(){
   PublishChart();
   for(int f=0;f<5;f++){
      datetime latest=iTime(_Symbol,frames[f],1);
      if(latest<=0 || latest==sent[f]) continue;
      MqlRates rates[];
      ArraySetAsSeries(rates,true);
      int count=CopyRates(_Symbol,frames[f],1,MathMin(1000,MathMax(1,HistoryBars)),rates);
      if(count<=0 || rates[0].time==sent[f]) continue;
      string body="[";
      int included=0;
      for(int i=count-1;i>=0;i--){
         if(rates[i].time<=sent[f]) continue;
         if(included>0) body+=",";
         body+=StringFormat("{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"time\":%I64d,\"open\":%s,\"high\":%s,\"low\":%s,\"close\":%s,\"tick_volume\":%I64d,\"spread\":%d}",
            _Symbol,names[f],(long)rates[i].time-OffsetForBar(rates[i].time)*60,
            DoubleToString(rates[i].open,_Digits),DoubleToString(rates[i].high,_Digits),
            DoubleToString(rates[i].low,_Digits),DoubleToString(rates[i].close,_Digits),
            rates[i].tick_volume,rates[i].spread);
         included++;
      }
      body+="]";
      char data[],result[];
      string headers="Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",response;
      int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
      if(size>0) ArrayResize(data,size-1);
      int status=WebRequest("POST",Endpoint,headers,5000,data,result,response);
      if(status==200) sent[f]=rates[0].time;
      else Print("Collector HTTP status ",status," error ",GetLastError());
   }
   PublishAccount();
}

void PublishChart(){
   if(!PublishLiveChart || _Symbol!="XAUUSD_l" || AccountInfoString(ACCOUNT_SERVER)!="LiteFinance-MT5-Live" || !TerminalInfoInteger(TERMINAL_CONNECTED)) return;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.time<=0 || tick.bid<=0 || tick.ask<tick.bid) return;
   long utc=(long)tick.time-OffsetForBar(tick.time)*60;
   long age=(long)TimeGMT()-utc;
   if(age<0 || age>30) return;
   string body=StringFormat("{\"symbol\":\"XAUUSD_l\",\"server\":\"LiteFinance-MT5-Live\",\"quote_time\":%I64d,\"bid\":%s,\"ask\":%s,\"candles\":{",utc,DoubleToString(tick.bid,_Digits),DoubleToString(tick.ask,_Digits));
   int included=0;
   int steps[]={60,300,900,3600,14400};
   for(int f=0;f<5;f++){
      MqlRates current[];
      if(CopyRates(_Symbol,frames[f],0,1,current)!=1) continue;
      long opened=(long)current[0].time-OffsetForBar(current[0].time)*60;
      if(opened>utc || utc>=opened+steps[f] || current[0].low<=0) continue;
      if(included>0) body+=",";
      body+=StringFormat("\"%s\":{\"time\":%I64d,\"open\":%s,\"high\":%s,\"low\":%s,\"close\":%s}",names[f],opened,DoubleToString(current[0].open,_Digits),DoubleToString(current[0].high,_Digits),DoubleToString(current[0].low,_Digits),DoubleToString(current[0].close,_Digits));
      included++;
   }
   if(included==0) return;
   body+="}}";
   char data[],result[];
   string headers="Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",response;
   int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(size>0) ArrayResize(data,size-1);
   int status=WebRequest("POST",LiveChartEndpoint,headers,800,data,result,response);
   static datetime lastLog=0;
   if(status!=200 && TimeLocal()-lastLog>=60){Print("Live chart HTTP status ",status," error ",GetLastError());lastLog=TimeLocal();}
}

string JsonString(string value){
   StringReplace(value,"\\","\\\\");
   StringReplace(value,"\"","\\\"");
   StringReplace(value,"\r","\\r");
   StringReplace(value,"\n","\\n");
   StringReplace(value,"\t","\\t");
   return "\""+value+"\"";
}
string Num(double value){return DoubleToString(value,8);}
void PublishAccount(){
   static ulong lastAttempt=0;
   ulong now=GetTickCount64();
   if(!PublishPositions || _Symbol!="XAUUSD_l" || AccountInfoString(ACCOUNT_SERVER)!="LiteFinance-MT5-Live" ||
      !TerminalInfoInteger(TERMINAL_CONNECTED) || (lastAttempt!=0 && now-lastAttempt<5000)) return;
   lastAttempt=now;
   MqlTick tick={};
   if(!SymbolInfoTick(_Symbol,tick) || tick.time<=0 || tick.bid<=0 || tick.ask<tick.bid)return;
   int total=PositionsTotal();
   if(total>500)return;
   string positions="[";
   for(int i=0;i<total;i++){
      ulong ticket=PositionGetTicket(i);
      if(ticket==0 || !PositionSelectByTicket(ticket))return;
      if(i>0)positions+=",";
      positions+="{\"ticket\":"+JsonString((string)ticket)+",\"symbol\":"+JsonString(PositionGetString(POSITION_SYMBOL))+
       ",\"side\":"+JsonString(PositionGetInteger(POSITION_TYPE)==POSITION_TYPE_BUY?"BUY":"SELL")+
       ",\"volume\":"+Num(PositionGetDouble(POSITION_VOLUME))+",\"entry\":"+Num(PositionGetDouble(POSITION_PRICE_OPEN))+
       ",\"sl\":"+Num(PositionGetDouble(POSITION_SL))+",\"tp\":"+Num(PositionGetDouble(POSITION_TP))+
       ",\"profit\":"+Num(PositionGetDouble(POSITION_PROFIT))+"}";
   }
   if(PositionsTotal()!=total)return;
   positions+="]";
   long mode=AccountInfoInteger(ACCOUNT_TRADE_MODE);
   string body="{\"account\":"+JsonString((string)AccountInfoInteger(ACCOUNT_LOGIN))+
    ",\"server\":"+JsonString(AccountInfoString(ACCOUNT_SERVER))+",\"currency\":"+JsonString(AccountInfoString(ACCOUNT_CURRENCY))+
    ",\"mode\":"+JsonString(mode==ACCOUNT_TRADE_MODE_REAL?"REAL":mode==ACCOUNT_TRADE_MODE_DEMO?"DEMO":"CONTEST")+
    ",\"symbol\":"+JsonString(_Symbol)+",\"balance\":"+Num(AccountInfoDouble(ACCOUNT_BALANCE))+
    ",\"equity\":"+Num(AccountInfoDouble(ACCOUNT_EQUITY))+",\"margin\":"+Num(AccountInfoDouble(ACCOUNT_MARGIN))+
    ",\"free_margin\":"+Num(AccountInfoDouble(ACCOUNT_MARGIN_FREE))+",\"profit\":"+Num(AccountInfoDouble(ACCOUNT_PROFIT))+
    ",\"bid\":"+Num(tick.bid)+",\"ask\":"+Num(tick.ask)+",\"quote_time\":"+(string)((long)tick.time-OffsetForBar(tick.time)*60)+
    ",\"connected\":true,\"positions\":"+positions+"}";
   char data[],result[];
   string headers="Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",response;
   int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(size<=0)return;
   ArrayResize(data,size-1);
   int status=WebRequest("POST",TelemetryEndpoint,headers,800,data,result,response);
   static datetime lastLog=0;
   if(status!=200 && TimeLocal()-lastLog>=60){Print("Position telemetry HTTP ",status," error ",GetLastError());lastLog=TimeLocal();}
}
