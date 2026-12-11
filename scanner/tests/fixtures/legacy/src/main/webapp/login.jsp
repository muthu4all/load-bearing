<%@ taglib uri="/WEB-INF/struts-html.tld" prefix="html" %>
<html:html>
<body>
  <h1>Apply for benefits</h1>
  <html:form action="/login">
    User name: <html:text property="username"/>
    Password: <html:password property="password"/>
    <html:submit value="Sign in"/>
  </html:form>
</body>
</html:html>
