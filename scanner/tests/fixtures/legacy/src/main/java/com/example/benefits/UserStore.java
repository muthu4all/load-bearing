package com.example.benefits;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;

public class UserStore {
    static boolean matches(String username, String passwordHash) {
        try (Connection c = DriverManager.getConnection(Config.get("db.url"), Config.get("db.user"), Config.get("db.password"));
             PreparedStatement ps = c.prepareStatement("SELECT 1 FROM users WHERE username = ? AND pw_hash = ?")) {
            ps.setString(1, username);
            ps.setString(2, passwordHash);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next();
            }
        } catch (Exception e) {
            e.printStackTrace();
            return false;
        }
    }
}
