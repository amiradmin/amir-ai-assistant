#property strict
#property version "1.00"
// Market-data collector only. No trade functions.
input string Endpoint="http://127.0.0.1:8030/bars";
input string CollectorToken="";
input int ServerUtcOffsetMinutes=120; // Set broker historical offset correctly; DST requires separate handling.
// Current closed candle only. Historical bars use the separate verified recovery path.
ENUM_TIMEFRAMES frames[]={PERIOD_M1,PERIOD_M5,PERIOD_M15,PERIOD_H1,PERIOD_H4};
string names[]={"M1","M5","M15","H1","H4"};
datetime sent[5];
int OnInit(){
   if(CollectorToken=="" || (ServerUtcOffsetMinutes!=120 && ServerUtcOffsetMinutes!=180)) return INIT_PARAMETERS_INCORRECT;
   EventSetTimer(15);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();}
void OnTimer(){
   for(int f=0;f<5;f++){
      MqlRates rates[];
      ArraySetAsSeries(rates,true);
      int count=CopyRates(_Symbol,frames[f],1,1,rates);
      if(count<=0 || rates[0].time==sent[f]) continue;
      string body="[";
      int included=0;
      for(int i=count-1;i>=0;i--){
         if(rates[i].time<=sent[f]) continue;
         if(included>0) body+=",";
         body+=StringFormat("{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"time\":%I64d,\"open\":%s,\"high\":%s,\"low\":%s,\"close\":%s,\"tick_volume\":%I64d,\"spread\":%d}",
            _Symbol,names[f],(long)rates[i].time-ServerUtcOffsetMinutes*60,
            DoubleToString(rates[i].open,_Digits),DoubleToString(rates[i].high,_Digits),
            DoubleToString(rates[i].low,_Digits),DoubleToString(rates[i].close,_Digits),
            rates[i].tick_volume,rates[i].spread);
         included++;
      }
      body+="]";
      char data[],result[];
      string headers="Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+
         "\r\nX-Server-Utc-Offset-Minutes: "+(string)ServerUtcOffsetMinutes+"\r\n",response;
      int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
      if(size>0) ArrayResize(data,size-1);
      int status=WebRequest("POST",Endpoint,headers,5000,data,result,response);
      if(status==200) sent[f]=rates[0].time;
      else if(status!=503) Print("Collector HTTP status ",status," error ",GetLastError(),
         " response ",CharArrayToString(result,0,WHOLE_ARRAY,CP_UTF8));
   }
}
