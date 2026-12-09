#property strict
#property version "1.03"
// Market-data collector only. No trade functions.
input string Endpoint="http://127.0.0.1:8030/bars";
input string CollectorToken="";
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
   EventSetTimer(15);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();}
void OnTimer(){
   for(int f=0;f<5;f++){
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
}
