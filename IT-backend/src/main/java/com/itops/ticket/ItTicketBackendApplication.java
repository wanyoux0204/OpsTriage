package com.itops.ticket;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
@MapperScan("com.itops.ticket.mapper")
public class ItTicketBackendApplication {

	public static void main(String[] args) {
		SpringApplication.run(ItTicketBackendApplication.class, args);
	}

}
