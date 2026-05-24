<%@ Page Language="VB"%>
<%@ Import namespace="System.Data" %>
<%@ Import namespace="eta" %>
<%@ Import Namespace="eterraarchive.jsp"%>

<script language="VB" runat="Server">
Dim useUtc As Byte
Dim timeZoneName As String
Dim item As Object
Dim cnt As Double
Dim strTemp As String
Dim SQLStmt As String
Dim updSQLStmt As String
Dim dsn As String
Dim sqlstmt2 As String
Dim pwd As String
Dim uid As String
Dim permission As String
Dim strSQL As String
Dim url As String
Dim sDataGroup As String
Dim i As Integer
Dim iPos As Integer
Dim sqlConditions As String
Dim rowcnt as Integer
dim recordingMode as Integer
dim keyTable as Integer
Dim recdefTable as DataTable
Dim rowIdx as Integer

Dim strOrderColumn As Object ' the order-by column 
Dim strOrderType As String ' ASC or DESC

Dim sGroupNameOrderType As String
Dim sStartTimeOrderType As String
Dim sCommentOrderType As String
Dim sEndTimeOrderType As String
Dim sStatusOrderType As String
Dim sLocationOrderType As String

Dim backclr As String
Dim convtState As Byte
Dim logininfo As eta.LoginInfo
Dim reader As IDataReader
Dim command As IDbCommand
Dim connection as IDbConnection
Dim query as  eterraarchive.jsp.Query
Dim dataAdapter as IDbDataAdapter
Dim dataSet as DataSet
dim dataTable as DataTable
Dim dataRows() as DataRow
Dim tableName as String
Dim row as DataRow
Dim scope As Integer
Dim scopeName As String

Dim region As String
Dim substn As String
Dim selected As String

Dim dbefore As String
Dim dafter As String
Dim resp1 As String
Dim resp2 As String
Dim resp3 As String

Dim td1 As Double
Dim td2 As Double
Dim td3 As Double
Dim td4 As Double

Dim sqlParams as ArrayList

Dim connectionString as String
Dim ProviderName as String
Dim colorName as String

</script>

<%
    Response.Buffer = True
    Response.AppendHeader("Expires", "0")
    Response.Expires = 0
    Response.Cache.SetNoStore()
    Response.AddHeader("pragma", "no-cache")

    logininfo = LoginInfo.GetLoginInfo()
    query = Session("query")
    if (not IsNothing(query)) then
       query.LastPage = "default"
    end if
  
    permission = Util.GetCookie("ArchivePermission", "dataanalysis")
    Server.Execute("../header.aspx?section=Data Analysis")

    region = "%"
    If Not IsNothing(Request.QueryString.GetValues("region")) Then
	region = Request.QueryString.Item("region")
    End If

    substn = "%"
    If Not IsNothing(Request.QueryString.GetValues("substn")) Then
	substn = Request.QueryString.Item("substn")
    End If

    If Not IsNothing(Request.QueryString.GetValues("dafter")) Then
	dafter = Request.QueryString.Item("dafter")
    End If

    If Not IsNothing(Request.QueryString.GetValues("dbefore")) Then
	dbefore = Request.QueryString.Item("dbefore")
    End If

    If Not IsNothing(Request.QueryString.GetValues("resp1"))  Then  
	resp1 = Request.QueryString.Item("resp1")
    End If

    If Not IsNothing(Request.QueryString.GetValues("resp2")) Then
	resp2 = Request.QueryString.Item("resp2")
    End If

    If Not IsNothing(Request.QueryString.GetValues("resp3")) Then
	resp3 = Request.QueryString.Item("resp3")
    End If

	%>

<HTML>
<HEAD runat="server">
	<!-- =============include all the stylesheets here=========== -->
	<title>E-terraarchive Data Analysis</title>
	<link rel="stylesheet" type="text/css" href="../stylesheet/global.css"> 

  	<script src="../script/Chart.bundle.js"></script>
	<script src="../script/utils.js"></script>
	<style>
	canvas{
		-moz-user-select: none;
		-webkit-user-select: none;
		-ms-user-select: none;
		 user-select: none;
	}
	</style>

<script LANGUAGE="JavaScript">
function goBack()
{
    var url = "default.aspx";
    window.parent.location.href = url;
}
function load(a)
{
	location.href = a;
}
</script>

</HEAD>
<BODY>
<form id=form1 name=form1 method="post" target="main"> 

<p>

<%

    ConnectionString ="Data Source=NCCEHIS_APP;User ID=eta_master;Password=eta_master"
    ProviderName="System.Data.OracleClient"

    connection = logininfo.CreateConnection(logininfo.DbConnType.Master)
    'connection = OracleConnexion(ConnectionString)
    connection.Open()

    command = connection.CreateCommand()
   
    command.CommandText = SQLStmt
    command.CommandType = CommandType.Text

    If IsNothing(dbefore) Then
    	SQLStmt = "select to_char(sysdate-1/24,'mm/dd/yyyy hh24:mi') d from dual"
    	command.CommandText = SQLStmt

	dataAdapter = logininfo.CreateDataAdapter()
    	dataSet = new System.Data.DataSet()

    	dataAdapter.SelectCommand = command
    	dataAdapter.Fill(dataSet)

    	dataTable = dataSet.Tables(0)
    	row = dataTable.Rows(0)
	dbefore = row("D") & ":00"
    End If


    If IsNothing(dafter) Then
    	SQLStmt = "select to_char(sysdate,'mm/dd/yyyy hh24:mi') d from dual"
    	command.CommandText = SQLStmt

	dataAdapter = logininfo.CreateDataAdapter()
    	dataSet = new System.Data.DataSet()

    	dataAdapter.SelectCommand = command
    	dataAdapter.Fill(dataSet)

    	dataTable = dataSet.Tables(0)
    	row = dataTable.Rows(0)
	dafter = row("D")  & ":00"
    End If
 
    %>
      <tr><td class=d1 align=center><a href="javascript:goBack()"> Back to Data analysis</a></td></tr>
    <%

SQLStmt = "select to_char(HIST_TIMESTAMP, 'mm/dd/yyyy hh24:mi:ss') HIST_TIMESTAMP, TRUNC(VALUE,2) VALUE from eta_user.ANL_2S d, eta_user. ANL_2S_key k " & _
	"where d.table_index=k.table_index and substn='SCADA-D' and id='SHZ' AND DEVICE='GPSENCC' and his_active_key=1 " & _
	"and HIST_TIMESTAMP >= to_date('" & dbefore & "','mm/dd/yyyy hh24:mi:ss') and HIST_TIMESTAMP < to_date('" & dafter & "','mm/dd/yyyy hh24:mi:ss')"   
    
'Response.Write( SQLStmt )


    command.CommandText = SQLStmt
    dataAdapter = logininfo.CreateDataAdapter()
    dataSet = new System.Data.DataSet()

    dataAdapter.SelectCommand = command
    dataAdapter.Fill(dataSet)
    dataSet = new System.Data.DataSet()
    dataAdapter.Fill(dataSet)
    dataTable = dataSet.Tables(0)
    rowcnt = dataTable.Rows.Count
    if (rowcnt > 0) Then
%>
	<p>

	<script>

		var conffreq = {
			type: 'line',
			data: {
				labels: [		
<%
     for i = 0 to rowcnt - 1
		row = dataTable.Rows(i)
	   	if (i > 0) Then
			Response.Write((","))
		end if
		
		Response.Write(("'" & row("HIST_TIMESTAMP") & "'"))
      next	
%>
		],
		datasets: [
		{	pointRadius: 1 , pointHoverRadius: 1 , 
			label: 'KSA',
			backgroundColor: window.chartColors.green, borderColor: window.chartColors.green, borderWidth: 1, 
		data: [
<%  
     for i = 0 to rowcnt - 1
		row = dataTable.Rows(i)
		if (i > 0) Then
			Response.Write((","))
		end if
		
		Response.Write(("'" & row("VALUE") & "'"))
     next	
%>
		],fill: false,},

		{	pointRadius: 1 , pointHoverRadius: 1 , 
			label: '',
			backgroundColor: window.chartColors.none, borderColor: window.chartColors.orange, borderWidth: .1, 
		data: [
<%  
     for i = 0 to rowcnt - 1
		row = dataTable.Rows(i)
		if (i > 0) Then
			Response.Write((","))
		end if
		
		Response.Write(("'60.05'"))
     next	
%>
		],fill: false,},

		{	pointRadius: 1 , pointHoverRadius: 1 , 
			label: '',
			backgroundColor: window.chartColors.none, borderColor: window.chartColors.orange, borderWidth: .1, 
		data: [
<%  
     for i = 0 to rowcnt - 1
		row = dataTable.Rows(i)
		if (i > 0) Then
			Response.Write((","))
		end if
		
		Response.Write(("'59.95'"))
     next	
%>
		],fill: false,}]},
		
		options: {legend: {display: false}, responsive: true, maintainAspectRatio: false, title: {display: true,text: 'KSA Frequency at: [<%=dbefore%>..<%=dafter%>]'},
		tooltips: {	mode: 'index',intersect: false,},
		hover: {mode: 'nearest',intersect: true},
		scales: {xAxes: [{display: true, scaleLabel: {display: true,labelString: ''}, ticks: {fontSize: 9}	}],
		yAxes: [{display: true, scaleLabel: {display: false,labelString: ''	}, ticks: {fontSize: 9}}]}}
	};


	</script>


<% end if %>

<br>
 
	<div style="height:50%; width:95%;">
		<canvas id="freq"></canvas>
	</div>


<br>
 				<table class="border" cellpadding="2"  cellspacing="0" border="0">
					<tr align="center">
						<th  align="center">Region</th>
						<th  align="center">Substation</th>
						<th  align="center">Device Type</th>
						<th  align="center">Device</th>
						<th  align="center">Before</th>
						<th  align="center">After</th>
						<th  align="center">Delta </th>					
						<th  align="center">Response 1</th>
						<th  align="center">Delta </th>					
		                     <th  align="center">Response 2</th>
						<th  align="center">Delta </th>					
						<th  align="center">Response 3</th>
						<th  align="center">Delta </th>					
					</tr>
					<tr align="center">
                           

<% 
    

    If Util.ArchiveUser.Contains("'") Then
        Throw New EtaException("ETA063", Util.ArchiveUser)
    End If
    If Util.UserPCName.Contains("'") Then
        Throw New EtaException("ETA063", Util.UserPCName)     
    End If


'Response.Write(SQLStmt)
  If IsNothing(resp1) Then
    	SQLStmt = "select to_char(sysdate-3/96,'mm/dd/yyyy hh24:mi') d from dual"
    	command.CommandText = SQLStmt

	dataAdapter = logininfo.CreateDataAdapter()
    	dataSet = new System.Data.DataSet()

    	dataAdapter.SelectCommand = command
    	dataAdapter.Fill(dataSet)

    	dataTable = dataSet.Tables(0)
    	row = dataTable.Rows(0)
	resp1 = row("D")  & ":00"
    End If

    If IsNothing(resp2) Then
    	SQLStmt = "select to_char(sysdate-2/96,'mm/dd/yyyy hh24:mi') d from dual"
    	command.CommandText = SQLStmt

	dataAdapter = logininfo.CreateDataAdapter()
    	dataSet = new System.Data.DataSet()

    	dataAdapter.SelectCommand = command
    	dataAdapter.Fill(dataSet)

    	dataTable = dataSet.Tables(0)
    	row = dataTable.Rows(0)
	resp2 = row("D")  & ":00"
    End If

    If IsNothing(resp3) Then
    	SQLStmt = "select to_char(sysdate-1/96,'mm/dd/yyyy hh24:mi') d from dual"
    	command.CommandText = SQLStmt

	dataAdapter = logininfo.CreateDataAdapter()
    	dataSet = new System.Data.DataSet()

    	dataAdapter.SelectCommand = command
    	dataAdapter.Fill(dataSet)

    	dataTable = dataSet.Tables(0)
    	row = dataTable.Rows(0)
	resp3 = row("D")  & ":00"
    End If


	
    SQLStmt = "select distinct(REGION) DIST from eta_user.units_stby where  SUBSTN like '" & substn & _
	"' order by 1"
    command.CommandText = SQLStmt

    dataAdapter = logininfo.CreateDataAdapter()
    dataSet = new System.Data.DataSet()

    dataAdapter.SelectCommand = command
    dataAdapter.Fill(dataSet)

    dataTable = dataSet.Tables(0)
    rowcnt = dataTable.Rows.Count

    Response.Write("<th  align=center>")
    Response.Write("<select size=1 name='REGION' OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>")
    Response.Write("<option value='%'> All [" & rowcnt & "] </option>")
    if (rowcnt > 0) Then
        	for i = 0 to rowcnt - 1
          		row = dataTable.Rows(i)
			selected = ""
			if (row("DIST")  = region)
				selected = "Selected"
			End If
            	Response.Write("<option value='" & row("DIST")  & "' " & selected & ">" & row("DIST") & "</option>")
		Next

	end if
    Response.Write("</select>")
    Response.Write("</th>")

'Response.Write(SQLStmt)



    SQLStmt = "select distinct(SUBSTN) DIST from eta_user.units_stby where   REGION like '" & region & _
		"'  order by 1"

    command.CommandText = SQLStmt
    dataAdapter = logininfo.CreateDataAdapter()
    dataSet = new System.Data.DataSet()

    dataAdapter.SelectCommand = command
    dataAdapter.Fill(dataSet)
    dataTable = dataSet.Tables(0)
    rowcnt = dataTable.Rows.Count

    Response.Write("<th  align=center>")
    Response.Write("<select size=1 name='SUBSTN' OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>")
    Response.Write("<option value='%'> All [" & rowcnt & "] </option>")
    if (rowcnt > 0) Then
        	for i = 0 to rowcnt - 1
          		row = dataTable.Rows(i)
			selected = ""
			if (row("DIST")  = substn)
				selected = "Selected"
			End If
            	Response.Write("<option value='" & row("DIST")  & "' " & selected & ">" & row("DIST") & "</option>")
		Next

	end if
    Response.Write("</select>")
    Response.Write("</th>")
   %>

    <th  align="center">	</th>
    <th  align="center">	</th>

    <th  align=center>
    <input name="before" value="<%=dbefore%>" OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>
    <A HREF="#" onClick="window.dateField = document.form1.before;window.dateFormat='1';calendar = window.open('../calendar.aspx','cal','WIDTH=240,HEIGHT=320')"><IMG width=18 height=18 SRC="../images/calendar3.gif" BORDER=0></A>
    </th>

    <th  align=center>
    <input name="after" value="<%=dafter%>" OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>
    <A HREF="#" onClick="window.dateField = document.form1.after;window.dateFormat='1';calendar = window.open('../calendar.aspx','cal','WIDTH=240,HEIGHT=320')"><IMG width=18 height=18 SRC="../images/calendar3.gif" BORDER=0></A>
    </th>
	
    <th  align="center">After-Before</th>

    <th  align=center>
    <input name="resp1" value="<%=resp1%>" OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>
    <A HREF="#" onClick="window.dateField = document.form1.resp1;window.dateFormat='1';calendar = window.open('../calendar.aspx','cal','WIDTH=240,HEIGHT=320')"><IMG width=18 height=18 SRC="../images/calendar3.gif" BORDER=0></A>
    </th>

    <th  align="center">After-Resp1</th>
	
    <th  align=center>
    <input name="resp2" value="<%=resp2%>" OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>
    <A HREF="#" onClick="window.dateField = document.form1.resp2;window.dateFormat='1';calendar = window.open('../calendar.aspx','cal','WIDTH=240,HEIGHT=320')"><IMG width=18 height=18 SRC="../images/calendar3.gif" BORDER=0></A>
    </th>

    <th  align="center">After-Resp2</th>

    <th  align=center>
    <input name="resp3" value="<%=resp3%>" OnChange=rChange(REGION.value,SUBSTN.value,before.value,after.value,resp1.value,resp2.value,resp3.value);>
    <A HREF="#" onClick="window.dateField = document.form1.resp3;window.dateFormat='1';calendar = window.open('../calendar.aspx','cal','WIDTH=240,HEIGHT=320')"><IMG width=18 height=18 SRC="../images/calendar3.gif" BORDER=0></A>
    </th>

    <th  align="center">After-Resp3</th>

    </tr>
    <tr align="center">
    <%  

    if (rowcnt > 0) Then                              
	    row = dataTable.Rows(0)                     
	end if


    SQLStmt = "select stb.REGION,stb.SUBSTN,stb.DEVTYP,stb.DEVICE, " & _
	" round(d1.value) before,round(r1.value) resp1 ,round(r2.value) resp2, round(r3.value) resp3, round(d2.value) after, " & _
	" round(d2.value-d1.value) delta1, round(r1.value-d1.value) delta2 ,round(r2.value-d1.value) delta3, round(r3.value-d1.value) delta4 " & _
	" from eta_user.units_stby stb, eta_user.anl_2s d1, eta_user.anl_2s d2, eta_user.anl_2s r1, eta_user.anl_2s r2, eta_user.anl_2s r3, eta_user.anl_2s_key k" & _
	" where k.substn=stb.substn and k.device=stb.device " & _
	" AND stb.REGION like '" & region & "' and stb.DEVICE<>'BLOCK1' and stb.DEVICE<>'BLOCK2' and stb.DEVICE<>'SVS'    and stb.SUBSTN like '" & substn &"'"  & _
	" and d1.table_index=k.table_index and d2.table_index=k.table_index" & _
	" and r1.table_index=k.table_index and r2.table_index=k.table_index and r3.table_index=k.table_index" & _
	" and d1.hist_timestamp=to_date('" & dbefore & "','mm/dd/yyyy hh24:mi:ss')" & _
	" and d2.hist_timestamp=to_date('" & dafter  & "','mm/dd/yyyy hh24:mi:ss')" & _
	" and r1.hist_timestamp=to_date('" & resp1 & "','mm/dd/yyyy hh24:mi:ss')" & _
	" and r2.hist_timestamp=to_date('" & resp2 & "','mm/dd/yyyy hh24:mi:ss')" & _
	" and r3.hist_timestamp=to_date('" & resp3 & "','mm/dd/yyyy hh24:mi:ss')" & _
	" and (d1.value>0.5 and d2.value>0.5 and abs(round(d2.value-d1.value))>=0 )" & _
	" and stb.REGION||'.'||stb.SUBSTN||'.'||stb.DEVICE in (select region||'.'||substn||'.'||id from eta_user.units_active) " & _
	" order by  delta1 desc, stb.REGION"
    
'Response.Write(SQLStmt)


    command.CommandText = SQLStmt
    dataAdapter = logininfo.CreateDataAdapter()
    dataSet = new System.Data.DataSet()

    dataAdapter.SelectCommand = command
    dataAdapter.Fill(dataSet)
    dataTable = dataSet.Tables(0)

	td1 =0.0
	td2 =0.0
	td3 =0.0
	td4 =0.0
	
    rowcnt = dataTable.Rows.Count
    if (rowcnt > 0) Then

	
    for i = 0 to rowcnt - 1
          row = dataTable.Rows(i)
	    td1 = td1 + row("DELTA1")
	    td2 = td2 + row("DELTA2")
	    td3 = td3 + row("DELTA3")
	    td4 = td4 + row("DELTA4")
		
	colorName = ""	

        Response.Write("<TR CLASS=D")
        if cnt mod 2  = 0 then
            Response.Write("0>")
        else
            Response.Write("1>")
        end if

            Response.Write("<TD align=center nowrap >" & row("REGION") & "</TD>")
            Response.Write("<TD align=center nowrap >" & row("SUBSTN") & "</TD>")
            Response.Write("<TD align=center nowrap >" & row("DEVTYP") & "</TD>")
            Response.Write("<TD align=center nowrap >" & row("DEVICE") & "</TD>")
            Response.Write("<TD align=center nowrap >" & row("BEFORE") & "</TD>")
            Response.Write("<TD align=center nowrap >" & row("AFTER") & "</TD>")

  	if row("DELTA1") > 0 then
		colorName ="style='background-color: lightgreen'"	    
        end if
       
  	if row("DELTA1") < 0 then
		colorName ="style='background-color: yellow'"	    
     end if
     Response.Write("<TD " & colorName  & " align=center nowrap >" & row("DELTA1") & "</TD>")
     
     Response.Write("<TD align=center nowrap >" & row("RESP1") & "</TD>")
  	if row("DELTA2") > 0 then
		colorName ="style='background-color: lightgreen'"	    
        end if
  	if row("DELTA2") < 0 then
		colorName ="style='background-color: yellow'"	    
        end if            
	Response.Write("<TD " & colorName  & " align=center nowrap >" & row("DELTA2") & "</TD>")
            

	Response.Write("<TD align=center nowrap >" & row("RESP2") & "</TD>")
  	if row("DELTA3") > 0 then
		colorName ="style='background-color: lightgreen'"	    
        end if
  	if row("DELTA3") < 0 then
		colorName ="style='background-color: yellow'"	    
        end if            
	Response.Write("<TD " & colorName  & " align=center nowrap >" & row("DELTA3") & "</TD>")

            
	Response.Write("<TD align=center nowrap >" & row("RESP3") & "</TD>")
  	if row("DELTA4") > 0 then
		colorName ="style='background-color: lightgreen'"	    
        end if
  	if row("DELTA4") < 0 then
		colorName ="style='background-color: yellow'"	    
        end if            
	Response.Write("<TD " & colorName  & " align=center nowrap >" & row("DELTA4") & "</TD>")
     Response.Write("</TR>")
     cnt = cnt + 1
    Next

	        Response.Write("<TR CLASS=D")
        if cnt mod 2  = 0 then
            Response.Write("0>")
        else
            Response.Write("1>")
        end if

            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD align=right  nowrap > Total</TD>")
            Response.Write("<TD style='background-color: red' align=center nowrap ><b>" & td1 & "</b></TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD style='background-color: red' align=center nowrap ><b>" & td2 & "</b></TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD style='background-color: red' align=center nowrap ><b>" & td3 & "</b></TD>")
            Response.Write("<TD align=center nowrap > </TD>")
            Response.Write("<TD style='background-color: red' align=center nowrap ><b>" & td4 & "</b></TD>")
            Response.Write("</TR>")

	%>
    </table>
    <%
    End If
    command.Connection.Close()
%>

</p>	
</form>

<script language="JavaScript">

function rChange(reg, sub, dbe, daf, r1, r2, r3)
{
	var a ="GovernerResponse.aspx?region="+reg+"&substn="+sub+"&dbefore="+dbe+"&dafter="+daf+"&resp1="+r1+"&resp2="+r2+"&resp3="+r3; 
	location.href = a;
}

</script>
<script>
		window.onload = function() 
		{
			//var f = document.getElementById('freq').getContext('2d');
			var el = document.getElementById('freq');
			var f = el.getContext('2d');
			window.myLine = new Chart(f, conffreq);			
		};
		//var colorNames = Object.keys(window.chartColors);
</script>  

</BODY>
</HTML>