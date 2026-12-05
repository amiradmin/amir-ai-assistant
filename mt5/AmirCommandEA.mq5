#property strict
#property version "4.10"
// Telemetry and dry-run historical recovery. No trading functions.
input string BaseUrl="http://127.0.0.1:8030";
input string CollectorToken="";
input int ServerUtcOffsetMinutes=120;
input int HistoryBars=120;
input bool EnableRecoveryDryRun=true;
const int MAX_RECOVERY_BARS=180;
string last_recovery_request="";
int recovery_history_failures=0;
int cycles=0;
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
   if(EnableRecoveryDryRun) Recovery();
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
   if(cycles++%6==0) Probe();
}

void Probe(){
   if(_Symbol!="XAUUSD_l")return;
   string spec="{\"symbol\":"+J(_Symbol)+",\"server\":"+J(AccountInfoString(ACCOUNT_SERVER))+
   ",\"offset_minutes\":"+(string)ServerUtcOffsetMinutes+
   ",\"contract_size\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_TRADE_CONTRACT_SIZE))+
   ",\"tick_size\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE))+
   ",\"tick_value_loss\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_VALUE_LOSS))+
   ",\"volume_min\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN))+
   ",\"volume_max\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX))+
   ",\"volume_step\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP))+
   ",\"point\":"+N(SymbolInfoDouble(_Symbol,SYMBOL_POINT))+
   ",\"stops_level\":"+(string)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL)+
   ",\"currency\":"+J(AccountInfoString(ACCOUNT_CURRENCY))+",\"sessions\":[";
   int included=0;
   for(int day=0;day<7;day++){
      for(uint i=0;i<32;i++){
         datetime from,to;
         if(!SymbolInfoSessionTrade(_Symbol,(ENUM_DAY_OF_WEEK)day,i,from,to))break;
         if(included++>0)spec+=",";
         spec+="{\"day\":"+(string)day+",\"from\":"+(string)(long)from+",\"to\":"+(string)(long)to+"}";
      }
   }
   spec+="],\"bars\":[";
   ENUM_TIMEFRAMES frames[]={PERIOD_M1,PERIOD_M5,PERIOD_M15,PERIOD_H1,PERIOD_H4};
   string names[]={"M1","M5","M15","H1","H4"};
   included=0;
   for(int f=0;f<5;f++){
      MqlRates rates[];
      ArraySetAsSeries(rates,true);
      int count=CopyRates(_Symbol,frames[f],1,MathMin(120,MathMax(1,HistoryBars)),rates);
      for(int i=count-1;i>=0;i--){
         if(included++>0)spec+=",";
         spec+="{\"timeframe\":"+J(names[f])+",\"server_time\":"+(string)(long)rates[i].time+
         ",\"open\":"+N(rates[i].open)+",\"high\":"+N(rates[i].high)+",\"low\":"+N(rates[i].low)+",\"close\":"+N(rates[i].close)+"}";
      }
   }
   spec+="]}";
   char data[],result[];
   string response;
   int size=StringToCharArray(spec,data,0,WHOLE_ARRAY,CP_UTF8);
   if(size>0)ArrayResize(data,size-1);
   int status=WebRequest("POST",BaseUrl+"/ea/probe","Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",5000,data,result,response);
   if(status!=200)Print("Probe HTTP ",status," error ",GetLastError());
}

int RecoveryPost(string path,string body,string &reply){
   char data[],result[];
   string headers;
   int size=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   if(size>0)ArrayResize(data,size-1);
   int status=WebRequest("POST",BaseUrl+path,"Content-Type: application/json\r\nX-Collector-Token: "+CollectorToken+"\r\n",
                         5000,data,result,headers);
   reply=CharArrayToString(result,0,WHOLE_ARRAY,CP_UTF8);
   return status;
}

bool RecoveryFrame(string name,ENUM_TIMEFRAMES &frame){
   if(name=="M1") frame=PERIOD_M1;
   else if(name=="M5") frame=PERIOD_M5;
   else if(name=="M15") frame=PERIOD_M15;
   else if(name=="H1") frame=PERIOD_H1;
   else if(name=="H4") frame=PERIOD_H4;
   else return false;
   return true;
}

void Recovery(){
   string server=AccountInfoString(ACCOUNT_SERVER);
   if(_Symbol!="XAUUSD_l" || server!="LiteFinance-MT5-Live")return;
   bool connected=(bool)TerminalInfoInteger(TERMINAL_CONNECTED);
   string peer="{\"server\":"+J(server)+",\"symbol\":"+J(_Symbol)+
               ",\"connected\":"+(connected?"true":"false");
   string heartbeat=peer;
   MqlTick sample={};
   if(connected && SymbolInfoTick(_Symbol,sample) && sample.time_msc>0)
      heartbeat+=",\"tick\":{\"server_msc\":"+(string)sample.time_msc+
                 ",\"bid\":"+N(sample.bid)+",\"ask\":"+N(sample.ask)+"}";
   string request;
   int status=RecoveryPost("/ea/recovery/next",heartbeat+"}",request);
   if(status!=200 || !connected)return;

   string fields[];
   if(StringSplit(request,',',fields)!=4)return;
   ENUM_TIMEFRAMES frame;
   if(!RecoveryFrame(fields[0],frame))return;
   long start=StringToInteger(fields[1]),end=StringToInteger(fields[2]),offset=StringToInteger(fields[3]);
   int step=PeriodSeconds(frame);
   if(start<=0 || start>=end || step<=0 || end-start>MAX_RECOVERY_BARS*step ||
      start%step!=0 || end%step!=0 || (offset!=120 && offset!=180))return;

   // CopyRates' ending timestamp is inclusive. Never request the next page's opening candle.
   MqlRates rates[];
   ArraySetAsSeries(rates,false);
   ResetLastError();
   int count=CopyRates(_Symbol,frame,(datetime)start,(datetime)(end-1),rates);
   int copy_error=GetLastError();
   bool synchronized=(bool)SeriesInfoInteger(_Symbol,frame,SERIES_SYNCHRONIZED);
   long first=SeriesInfoInteger(_Symbol,frame,SERIES_FIRSTDATE);
   long last=SeriesInfoInteger(_Symbol,frame,SERIES_LASTBAR_DATE);
   bool bracketed=first>0 && first<=start && last>=end;
   bool empty=count<=0 && bracketed && (copy_error==0 || copy_error==4401);
   bool available=synchronized && count<=MAX_RECOVERY_BARS && (count>0 || empty);
   if(request!=last_recovery_request){
      last_recovery_request=request;
      recovery_history_failures=0;
   }
   if(!available && ++recovery_history_failures<3)return;

   string bars="[";
   if(available && count>0){
      int included=0;
      for(int i=0;i<count;i++){
         long stamp=(long)rates[i].time;
         if(stamp<start || stamp>=end || stamp%step!=0)continue;
         if(included++>0)bars+=",";
         bars+="{\"timeframe\":"+J(fields[0])+",\"server_time\":"+(string)stamp+
               ",\"open\":"+N(rates[i].open)+",\"high\":"+N(rates[i].high)+
               ",\"low\":"+N(rates[i].low)+",\"close\":"+N(rates[i].close)+
               ",\"tick_volume\":"+(string)rates[i].tick_volume+",\"spread\":"+(string)rates[i].spread+"}";
      }
   }
   bars+="]";
   string body=peer+",\"timeframe\":"+J(fields[0])+",\"start\":"+(string)start+
               ",\"end\":"+(string)end+",\"offset_minutes\":"+(string)offset+
               ",\"history_available\":"+(available?"true":"false")+",\"bars\":"+bars+"}";
   string reply;
   status=RecoveryPost("/ea/recovery/page",body,reply);
   if(status==200){
      last_recovery_request="";
      recovery_history_failures=0;
   }else if(status>=400 && status!=404){
      Print("Dry-run recovery page rejected. HTTP ",status);
   }
}
