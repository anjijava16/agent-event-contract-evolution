package com.event.contract.gateway;

import com.event.contract.web.ApiKeyFilter;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

@SpringBootApplication
public class GatewayApplication {
    public static void main(String[] args) {
        SpringApplication.run(GatewayApplication.class, args);
    }

    @Bean
    ApiKeyFilter apiKeyFilter(@Value("${app.api-key}") String apiKey) {
        return new ApiKeyFilter(apiKey);
    }
}
